"""Decoder-only Transformer written for Phoenix, initialized from scratch.

PyTorch supplies tensor/autograd kernels, not a pretrained model. This is an
experimental text-only research foundation, not a trained assistant.
"""
from dataclasses import dataclass
import math

import torch
from torch import nn
from torch.nn import functional as F


@dataclass(frozen=True)
class ModelConfig:
    vocab_size: int = 258
    width: int = 256
    layers: int = 6
    heads: int = 8
    kv_heads: int = 2
    hidden: int = 768
    context: int = 1024
    dropout: float = 0.0

    def __post_init__(self):
        for value in (self.vocab_size, self.width, self.layers, self.heads,
                      self.kv_heads, self.hidden, self.context):
            if type(value) is not int or value <= 0:
                raise ValueError("Positive integer model dimensions required")
        if (self.vocab_size != 258 or self.width % self.heads
                or self.heads % self.kv_heads or (self.width // self.heads) % 2):
            raise ValueError("Invalid vocabulary, grouped attention or rotary dimensions")
        if self.context < 2 or not 0 <= self.dropout < 1:
            raise ValueError("Invalid context or dropout")

    @classmethod
    def smoke(cls):
        return cls(width=64, layers=2, heads=4, kv_heads=2, hidden=128, context=64)

    @classmethod
    def research(cls):
        # Scaling experiment, not a quality or hardware guarantee.
        return cls(width=768, layers=18, heads=12, kv_heads=4,
                   hidden=2048, context=4096)


class RMSNorm(nn.Module):
    def __init__(self, width: int):
        super().__init__()
        self.weight = nn.Parameter(torch.ones(width))

    def forward(self, x):
        normed = x.float() * torch.rsqrt(x.float().pow(2).mean(-1, keepdim=True) + 1e-6)
        return normed.to(x.dtype) * self.weight.to(x.dtype)


def rotate_half(x):
    first, second = x.chunk(2, dim=-1)
    return torch.cat((-second, first), dim=-1)


class CausalAttention(nn.Module):
    def __init__(self, config: ModelConfig):
        super().__init__()
        self.heads, self.kv_heads = config.heads, config.kv_heads
        self.dim = config.width // config.heads
        self.dropout = config.dropout
        self.q = nn.Linear(config.width, self.heads * self.dim, bias=False)
        self.k = nn.Linear(config.width, self.kv_heads * self.dim, bias=False)
        self.v = nn.Linear(config.width, self.kv_heads * self.dim, bias=False)
        self.out = nn.Linear(config.width, config.width, bias=False)
        freqs = 1.0 / (10000 ** (torch.arange(0, self.dim, 2).float() / self.dim))
        angles = torch.outer(torch.arange(config.context).float(), freqs)
        angles = torch.cat((angles, angles), dim=-1)
        self.register_buffer("cos", angles.cos(), persistent=False)
        self.register_buffer("sin", angles.sin(), persistent=False)

    def forward(self, x):
        batch, length, _ = x.shape
        def split(proj, heads):
            return proj(x).view(batch, length, heads, self.dim).transpose(1, 2)
        q, k, v = split(self.q, self.heads), split(self.k, self.kv_heads), split(self.v, self.kv_heads)
        cos = self.cos[:length].to(q.dtype)[None, None, :, :]
        sin = self.sin[:length].to(q.dtype)[None, None, :, :]
        q = q * cos + rotate_half(q) * sin
        k = k * cos + rotate_half(k) * sin
        # Explicit repetition is portable to the CPU smoke runtime.
        groups = self.heads // self.kv_heads
        if groups > 1:
            k = k.repeat_interleave(groups, dim=1)
            v = v.repeat_interleave(groups, dim=1)
        y = F.scaled_dot_product_attention(q, k, v, is_causal=True,
                                           dropout_p=self.dropout if self.training else 0.0)
        return self.out(y.transpose(1, 2).contiguous().view(batch, length, -1))


class Block(nn.Module):
    def __init__(self, config: ModelConfig):
        super().__init__()
        self.attn_norm = RMSNorm(config.width)
        self.attn = CausalAttention(config)
        self.mlp_norm = RMSNorm(config.width)
        self.gate = nn.Linear(config.width, config.hidden, bias=False)
        self.up = nn.Linear(config.width, config.hidden, bias=False)
        self.down = nn.Linear(config.hidden, config.width, bias=False)

    def forward(self, x):
        x = x + self.attn(self.attn_norm(x))
        h = self.mlp_norm(x)
        return x + self.down(F.silu(self.gate(h)) * self.up(h))


class PhoenixTransformer(nn.Module):
    def __init__(self, config: ModelConfig):
        super().__init__()
        self.config = config
        self.embedding = nn.Embedding(config.vocab_size, config.width)
        self.blocks = nn.ModuleList(Block(config) for _ in range(config.layers))
        self.norm = RMSNorm(config.width)
        self.head = nn.Linear(config.width, config.vocab_size, bias=False)
        self.head.weight = self.embedding.weight
        for module in self.modules():
            if isinstance(module, (nn.Linear, nn.Embedding)) and module is not self.head:
                nn.init.normal_(module.weight, mean=0.0, std=0.02)
        # Scale residual projections at initialization.
        for block in self.blocks:
            for layer in (block.attn.out, block.down):
                nn.init.normal_(layer.weight, mean=0.0, std=0.02 / math.sqrt(2 * config.layers))

    def forward(self, tokens, targets=None):
        if tokens.ndim != 2 or tokens.dtype != torch.long or not 1 <= tokens.shape[1] <= self.config.context:
            raise ValueError("Expected bounded [batch, length] int64 tokens")
        x = self.embedding(tokens)
        for block in self.blocks:
            x = block(x)
        logits = self.head(self.norm(x))
        loss = None
        if targets is not None:
            if targets.shape != tokens.shape or targets.dtype != torch.long:
                raise ValueError("Target shape and dtype must match tokens")
            loss = F.cross_entropy(logits.reshape(-1, self.config.vocab_size), targets.reshape(-1))
        return logits, loss

    @torch.no_grad()
    def generate(self, tokens, *, max_new_tokens: int = 64, eos_id: int = 257):
        """Bounded greedy generation; no tools, external calls or implicit storage."""
        if self.training:
            raise RuntimeError("Set eval mode before generation")
        if type(max_new_tokens) is not int or not 0 <= max_new_tokens <= 512:
            raise ValueError("Invalid generation budget")
        if (tokens.ndim != 2 or tokens.shape[0] != 1
                or not 1 <= tokens.shape[1] <= self.config.context or tokens.dtype != torch.long):
            raise ValueError("Expected one bounded nonempty prompt")
        if tokens.shape[1] + max_new_tokens > self.config.context:
            raise ValueError("Generation exceeds context; shorten prompt or budget")
        for _ in range(max_new_tokens):
            logits, _ = self(tokens)
            next_token = logits[:, -1, :].argmax(dim=-1, keepdim=True)
            tokens = torch.cat((tokens, next_token), dim=1)
            if int(next_token.item()) == eos_id:
                break
        return tokens
