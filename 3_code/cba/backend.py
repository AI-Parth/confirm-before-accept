"""One generate() interface over two implementations: vLLM (raw token-id prompts, i.e. the
completions path, no chat endpoint) and HF transformers (batched, left padding).

All prompts are token-id lists so that probes are built from stored thinking token ids and
never from re-tokenised text.
"""
from __future__ import annotations

import os
import platform
from dataclasses import dataclass, field
from typing import Optional

import config


@dataclass
class Gen:
    token_ids: list[int]
    text: str
    logprobs: list[float] = field(default_factory=list)   # logprob of each generated token
    token_strs: list[str] = field(default_factory=list)   # decoded piece per token (for span maps)
    finish_reason: str = ""                               # "stop" | "length"


def pick_dtype() -> str:
    import torch
    if not torch.cuda.is_available():
        return "float32"
    major, _ = torch.cuda.get_device_capability()
    return "bfloat16" if major >= 8 else "float16"   # T4 (7.5) -> fp16; RTX 5070 (12.0) -> bf16


def env_info() -> dict:
    import torch
    import transformers
    info = dict(python=platform.python_version(), torch=torch.__version__,
                cuda=torch.version.cuda, transformers=transformers.__version__,
                gpu=torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
                dtype=pick_dtype())
    try:
        import vllm
        info["vllm"] = vllm.__version__
    except Exception:  # noqa: BLE001
        info["vllm"] = None
    return info


class Backend:
    name = "base"

    def __init__(self, model_key: str):
        from transformers import AutoTokenizer
        self.model_key = model_key
        self.model_id = config.MODELS[model_key]
        self.tok = AutoTokenizer.from_pretrained(self.model_id)
        self.think_end_id = self.tok.convert_tokens_to_ids("</think>")
        self.think_start_id = self.tok.convert_tokens_to_ids("<think>")
        self.eos_ids = sorted({self.tok.eos_token_id,
                               self.tok.convert_tokens_to_ids("<|im_end|>"),
                               self.tok.convert_tokens_to_ids("<|endoftext|>")} - {None})

    # ---------------------------------------------------------------- prompts (token ids)
    def chat_ids(self, problem: str, thinking: bool) -> list[int]:
        text = self.tok.apply_chat_template(
            [{"role": "user", "content": config.user_prompt(problem)}],
            tokenize=False, add_generation_prompt=True, enable_thinking=thinking)
        return self.tok.encode(text, add_special_tokens=False)

    def think_prompt_ids(self, problem: str, prefill: str = "") -> list[int]:
        """chat template (thinking on) + '<think>\\n' [+ prefill text]."""
        ids = self.chat_ids(problem, thinking=True)
        ids = ids + self.encode("<think>\n" + prefill)
        return ids

    def encode(self, text: str) -> list[int]:
        return self.tok.encode(text, add_special_tokens=False)

    def decode(self, ids: list[int]) -> str:
        return self.tok.decode(ids, skip_special_tokens=False)

    # ---------------------------------------------------------------- generation
    def generate(self, prompts: list[list[int]], *, temperature: float, max_tokens,  # int or per-prompt list
                 top_p: float = 1.0, seeds: Optional[list[int]] = None,
                 stop_token_ids: Optional[list[int]] = None, logprobs: bool = False,
                 min_tokens: int = 0) -> list[Gen]:
        raise NotImplementedError


class VLLMBackend(Backend):
    name = "vllm"

    def __init__(self, model_key: str, gpu_memory_utilization: float = None, max_model_len: int = None):
        super().__init__(model_key)
        from vllm import LLM
        gmu = gpu_memory_utilization or float(os.environ.get("CBA_GPU_UTIL", "0.85"))
        # longest sequence: ~400 prompt + thinking cap + forced end + 1,536 answer
        max_model_len = max_model_len or int(os.environ.get(
            "CBA_MAX_LEN", str(config.THINK["max_think_tokens"] + config.THINK["max_answer_tokens"] + 512)))
        self.llm = LLM(model=self.model_id, dtype=pick_dtype(), gpu_memory_utilization=gmu,
                       max_model_len=max_model_len, seed=config.GLOBAL_SEED,
                       enable_prefix_caching=True,
                       enforce_eager=os.environ.get("CBA_EAGER", "0") == "1",
                       tensor_parallel_size=1)

    def generate(self, prompts, *, temperature, max_tokens, top_p=1.0, seeds=None,
                 stop_token_ids=None, logprobs=False, min_tokens=0):
        from vllm import SamplingParams
        from vllm.inputs import TokensPrompt
        params = []
        for i in range(len(prompts)):
            params.append(SamplingParams(
                temperature=temperature, top_p=top_p if temperature > 0 else 1.0,
                max_tokens=max_tokens[i] if isinstance(max_tokens, list) else max_tokens,
                seed=None if seeds is None else seeds[i],
                stop_token_ids=(stop_token_ids or []) + self.eos_ids,
                include_stop_str_in_output=True, skip_special_tokens=False,
                logprobs=1 if logprobs else None, detokenize=True, min_tokens=min_tokens))
        outs = self.llm.generate([TokensPrompt(prompt_token_ids=p) for p in prompts], params,
                                 use_tqdm=True)
        res = []
        for o in outs:
            c = o.outputs[0]
            ids = list(c.token_ids)
            lps, strs = [], []
            if logprobs and c.logprobs:
                for tid, d in zip(ids, c.logprobs):
                    lp = d.get(tid)
                    lps.append(float(lp.logprob) if lp is not None else float("nan"))
                    strs.append(lp.decoded_token if lp is not None and lp.decoded_token is not None
                                else self.tok.decode([tid]))
            res.append(Gen(token_ids=ids, text=c.text, logprobs=lps, token_strs=strs,
                           finish_reason="length" if c.finish_reason == "length" else "stop"))
        return res


class HFBackend(Backend):
    name = "transformers"

    def __init__(self, model_key: str, batch_size: int = None):
        super().__init__(model_key)
        import torch
        from transformers import AutoModelForCausalLM
        self.torch = torch
        dt = {"bfloat16": torch.bfloat16, "float16": torch.float16, "float32": torch.float32}[pick_dtype()]
        self.model = AutoModelForCausalLM.from_pretrained(self.model_id, dtype=dt,
                                                          attn_implementation="sdpa").cuda().eval()
        self.batch_size = batch_size or int(os.environ.get("CBA_HF_BATCH", "8"))
        self.pad_id = self.tok.pad_token_id if self.tok.pad_token_id is not None else self.eos_ids[0]

    def generate(self, prompts, *, temperature, max_tokens, top_p=1.0, seeds=None,
                 stop_token_ids=None, logprobs=False, min_tokens=0):
        torch = self.torch
        stops = (stop_token_ids or []) + self.eos_ids
        results: list[Optional[Gen]] = [None] * len(prompts)
        # group by seed so each batch shares one RNG state; sort by length to reduce padding
        order = sorted(range(len(prompts)), key=lambda i: ((seeds or [0] * len(prompts))[i], len(prompts[i])))
        groups: dict = {}
        for i in order:
            groups.setdefault(None if seeds is None else seeds[i], []).append(i)
        for seed, idxs in groups.items():
            for s in range(0, len(idxs), self.batch_size):
                batch = idxs[s:s + self.batch_size]
                L = max(len(prompts[i]) for i in batch)
                inp = torch.full((len(batch), L), self.pad_id, dtype=torch.long)
                att = torch.zeros((len(batch), L), dtype=torch.long)
                for r, i in enumerate(batch):
                    p = prompts[i]
                    inp[r, L - len(p):] = torch.tensor(p)
                    att[r, L - len(p):] = 1
                if seed is not None:
                    torch.manual_seed(seed)
                mt = [max_tokens[i] if isinstance(max_tokens, list) else max_tokens for i in batch]
                kw = dict(max_new_tokens=max(mt), eos_token_id=stops, pad_token_id=self.pad_id,
                          return_dict_in_generate=True, min_new_tokens=min_tokens or None)
                if temperature > 0:
                    kw.update(do_sample=True, temperature=temperature, top_p=top_p)
                else:
                    kw.update(do_sample=False, temperature=None, top_p=None, top_k=None)
                with torch.no_grad():
                    out = self.model.generate(input_ids=inp.cuda(), attention_mask=att.cuda(), **kw)
                seqs = out.sequences[:, L:].tolist()
                del out
                for r, i in enumerate(batch):
                    ids = seqs[r]
                    cut = len(ids)
                    for k, t in enumerate(ids):
                        if t in stops:
                            cut = k + 1
                            break
                    ids = ids[:min(cut, mt[r])]
                    fin = "stop" if ids and ids[-1] in stops else "length"
                    lps = self._token_logprobs(prompts[i], ids, temperature) if logprobs else []
                    strs = [self.tok.decode([t]) for t in ids] if logprobs else []
                    text = self.tok.decode([t for t in ids if t not in self.eos_ids], skip_special_tokens=False)
                    results[i] = Gen(token_ids=ids, text=text, logprobs=lps, token_strs=strs, finish_reason=fin)
        return results  # type: ignore[return-value]

    def _token_logprobs(self, prompt: list[int], gen: list[int], temperature: float) -> list[float]:
        """Raw log-prob (before temperature / top-p, as vLLM's default logprobs_mode) of each
        generated token, recomputed with one forward pass in 256-position chunks to bound memory."""
        torch = self.torch
        if not gen:
            return []
        ids = torch.tensor([prompt + gen], device="cuda")
        with torch.no_grad():
            h = self.model.model(input_ids=ids).last_hidden_state[0, len(prompt) - 1:-1]
            out = []
            for s in range(0, h.shape[0], 256):
                lp = torch.log_softmax(self.model.lm_head(h[s:s + 256]).float(), dim=-1)
                tgt = torch.tensor(gen[s:s + 256], device="cuda")
                out.extend(lp.gather(1, tgt[:, None])[:, 0].tolist())
        return out


def make_backend(model_key: str, kind: Optional[str] = None) -> Backend:
    kind = kind or os.environ.get("CBA_BACKEND", "vllm")
    if kind == "vllm":
        return VLLMBackend(model_key)
    if kind in ("hf", "transformers"):
        return HFBackend(model_key)
    raise ValueError(kind)
