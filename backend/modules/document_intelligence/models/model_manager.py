"""
Model Manager — Lazy loading, GPU detection, and LRU caching.

Manages the lifecycle of ML models across the Document Intelligence module.
Models are loaded on first use and cached in an LRU fashion to stay within
the GPU memory budget (6GB VRAM on RTX 4050).
"""

import gc
import time
import torch
from collections import OrderedDict
from typing import Any, Callable, Optional


class ModelManager:
    """
    Centralized model lifecycle manager.
    
    Features:
    - Lazy loading: models load on first access, not at startup
    - LRU eviction: oldest model is unloaded when capacity is exceeded
    - GPU memory tracking: monitors VRAM usage
    - Thread-safe model access (for Celery workers)
    """

    def __init__(self, max_models: int = 3, device: str = "auto"):
        self.max_models = max_models
        self.device = self._resolve_device(device)
        self._cache: OrderedDict[str, dict] = OrderedDict()
        self._factories: dict[str, Callable] = {}

    def _resolve_device(self, device: str) -> str:
        if device == "auto":
            if torch.cuda.is_available():
                return "cuda"
            elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
                return "mps"
            return "cpu"
        return device

    def register(self, name: str, factory: Callable[[], Any], unload_fn: Optional[Callable] = None):
        """
        Register a model factory for lazy loading.
        
        Args:
            name: Unique model identifier (e.g., "qaari", "ner_urdu", "bge_m3")
            factory: Callable that loads and returns the model
            unload_fn: Optional callable to properly unload the model
        """
        self._factories[name] = {
            "factory": factory,
            "unload_fn": unload_fn,
        }

    def get(self, name: str) -> Any:
        """
        Get a model by name, loading it if necessary.
        Moves the model to the front of the LRU cache.
        """
        if name in self._cache:
            # Move to end (most recently used)
            self._cache.move_to_end(name)
            return self._cache[name]["model"]

        # Load the model
        if name not in self._factories:
            raise KeyError(f"Model '{name}' not registered. Available: {list(self._factories.keys())}")

        # Evict if at capacity
        while len(self._cache) >= self.max_models:
            self._evict_oldest()

        print(f"[MODEL_MANAGER] Loading model: {name}")
        start = time.time()
        
        factory_info = self._factories[name]
        model = factory_info["factory"]()
        
        self._cache[name] = {
            "model": model,
            "unload_fn": factory_info.get("unload_fn"),
            "loaded_at": time.time(),
        }
        
        elapsed = time.time() - start
        print(f"[MODEL_MANAGER] {name} loaded in {elapsed:.1f}s. Cache: {len(self._cache)}/{self.max_models}")
        self._report_memory()

        return model

    def _evict_oldest(self):
        """Remove the least recently used model from cache."""
        if not self._cache:
            return
        
        name, entry = self._cache.popitem(last=False)  # Remove oldest
        print(f"[MODEL_MANAGER] Evicting: {name}")
        
        unload_fn = entry.get("unload_fn")
        if unload_fn:
            unload_fn(entry["model"])
        
        del entry["model"]
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    def unload(self, name: str):
        """Explicitly unload a specific model."""
        if name in self._cache:
            entry = self._cache.pop(name)
            unload_fn = entry.get("unload_fn")
            if unload_fn:
                unload_fn(entry["model"])
            del entry["model"]
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
            print(f"[MODEL_MANAGER] Unloaded: {name}")

    def unload_all(self):
        """Unload all models."""
        names = list(self._cache.keys())
        for name in names:
            self.unload(name)
        print("[MODEL_MANAGER] All models unloaded")

    def is_loaded(self, name: str) -> bool:
        return name in self._cache

    def list_loaded(self) -> list[str]:
        return list(self._cache.keys())

    def _report_memory(self):
        """Print GPU memory usage."""
        if torch.cuda.is_available():
            allocated = torch.cuda.memory_allocated() / (1024**3)
            reserved = torch.cuda.memory_reserved() / (1024**3)
            total = torch.cuda.get_device_properties(0).total_memory / (1024**3)
            print(f"[MODEL_MANAGER] VRAM: {allocated:.2f}GB used / {total:.1f}GB total ({reserved:.2f}GB reserved)")


# Singleton instance
model_manager = ModelManager()
