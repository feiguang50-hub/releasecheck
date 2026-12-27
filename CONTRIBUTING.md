# Contributing

Install with Python 3.10+ in a virtual environment and run the offline suite.

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

For a parsing or compatibility bug, include the smallest possible anonymous workflow fragment, a made-up preset, and the expected exit code. Omit tokens, private URLs, repository names and real deployment values. Reproduce the issue using a local file before proposing a new rule.

Keep field names visible and input values out of diagnostics. Include an example where the change matters and one where the saved preset makes the change irrelevant.
