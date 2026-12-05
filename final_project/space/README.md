---
title: DataPact
emoji: 🧾
colorFrom: blue
colorTo: gray
sdk: streamlit
sdk_version: 1.68.0
python_version: "3.11"
app_file: app/streamlit_app.py
pinned: false
short_description: Catch broken columns in a data batch and explain why
---

# DataPact demo

Pick a batch of the census income feed, or upload one, and DataPact will:

- profile every column against a reference sample;
- score each column with a trained defect detector;
- draft a data contract from the feed's PDF data dictionary;
- test the contract against the batch;
- explain each failure, citing the dictionary.

The **Break it** page plants a defect of your choice in the live batch and reruns the whole pipeline, so you can watch what gets caught and what slips through.

The LLM features use OpenRouter's free tier when the Space has an `OPENROUTER_API_KEY` secret. Without one, a deterministic offline mode is used, and the app says which mode is running.

Source and full write-up: see the project repository.
