# Contributing

Thank you for helping improve Karachi Transit AI. Keep changes focused, tested, and honest about the source and accuracy of transport data.

## Before making a change

1. Check existing issues and pull requests to avoid duplicate work.
2. For a substantial change, open an issue first to discuss the problem and proposed approach.
3. Do not include private credentials, personal data, or unverified transport claims.

## Development setup

1. Follow the installation steps in [README.md](README.md).
2. Create a feature branch from `main`:

   ```bash
   git switch -c feat/short-description
   ```

3. Make a focused change.
4. Run the relevant tests, then run the full suite:

   ```bash
   pytest
   ```

## Pull request expectations

- Explain the problem and the change.
- Link the related issue when one exists.
- Include screenshots for visible UI changes where useful.
- Add or update tests for changed behavior.
- Describe the source and verification status of any transport data.
- Confirm that no secrets, local databases, cache files, or unrelated files are included.

## Commit messages

Use clear, action-oriented messages, for example:

- `docs: improve setup instructions`
- `fix: handle ambiguous stop names`
- `test: cover one-transfer route search`

## Data quality rule

Do not label a route, fare, arrival time, traffic condition, or alert as verified unless a credible source supports that specific claim. Keep demo records clearly marked as demo data.
