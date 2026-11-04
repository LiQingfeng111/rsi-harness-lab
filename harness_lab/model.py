from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import time

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer


@dataclass
class GenerationRecord:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_s: float
    attempt: int


class LocalHFPolicy:
    def __init__(self, model_path: Path, max_new_tokens: int = 192, batch_size: int = 4):
        self.model_path = model_path
        self.max_new_tokens = max_new_tokens
        self.batch_size = batch_size
        torch.set_num_threads(max(1, min(20, os.cpu_count() or 1)))
        self.tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
        if self.tokenizer.pad_token_id is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        # Decoder-only batched generation requires left padding so every row's
        # generated continuation starts at the same output offset.
        self.tokenizer.padding_side = 'left'
        self.model = AutoModelForCausalLM.from_pretrained(
            model_path,
            local_files_only=True,
            dtype=torch.float32,
            low_cpu_mem_usage=True,
        )
        self.model.eval()
        self.model.config.pad_token_id = self.tokenizer.pad_token_id
        self.model_name = model_path.name

    def _prompt(self, system_prompt: str, task_prompt: str) -> str:
        messages = [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': 'Complete this Python function. Output only executable code.\n\n' + task_prompt},
        ]
        return self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)

    def generate(self, system_prompt: str, task_prompts: list[str], seed: int) -> list[GenerationRecord]:
        prompts = [self._prompt(system_prompt, p) for p in task_prompts]
        tokenized = self.tokenizer(prompts, return_tensors='pt', padding=True, truncation=False)
        torch.manual_seed(seed)
        started = time.perf_counter()
        with torch.inference_mode():
            output = self.model.generate(
                **tokenized,
                max_new_tokens=self.max_new_tokens,
                do_sample=True,
                temperature=0.2,
                top_p=0.95,
                repetition_penalty=1.05,
                pad_token_id=self.tokenizer.pad_token_id,
                eos_token_id=self.tokenizer.eos_token_id,
            )
        elapsed = time.perf_counter() - started
        input_width = tokenized['input_ids'].shape[1]
        records: list[GenerationRecord] = []
        for i in range(len(prompts)):
            new_tokens = output[i, input_width:]
            text = self.tokenizer.decode(new_tokens, skip_special_tokens=True)
            eos_positions = (new_tokens == self.tokenizer.eos_token_id).nonzero(as_tuple=False)
            generated_count = int(eos_positions[0].item() + 1) if len(eos_positions) else int(new_tokens.numel())
            records.append(GenerationRecord(
                text=text,
                model=self.model_name,
                input_tokens=int(tokenized['attention_mask'][i].sum().item()),
                output_tokens=generated_count,
                latency_s=elapsed / len(prompts),
                attempt=0,
            ))
        return records
