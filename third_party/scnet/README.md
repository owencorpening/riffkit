# Vendored SCNet code

From <https://github.com/starrytong/SCNet> at commit
`5d95bf96b19c3eede63248d171efeca8e3abb948`, MIT License (see `LICENSE`).

- `SCNet.py`, `separation.py`: the model, unmodified apart from the license
  header added at the top.
- `apply.py`: segmented inference, modified for riffkit. The `accelerate`
  dependency is removed (the device is passed in), tqdm progress is replaced
  by plain lines, and `center_trim` and `DummyPoolExecutor` are copied in from
  `scnet/utils.py`.

No weights live here. `scnet_separate.py` at the repository root downloads
and verifies them; see `THIRD_PARTY.md`.
