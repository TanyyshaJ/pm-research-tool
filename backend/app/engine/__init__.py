"""Free research engine (v2): open models on free API tiers, free search, own page reader.

Nothing here costs money. Every model call goes through ``router.Router``, which keeps each
provider inside its free-tier limits and falls back to the next provider when one is full.
"""
