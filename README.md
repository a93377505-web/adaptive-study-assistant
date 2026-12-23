# Study Companion — Standalone Local Study Assistant

A standalone study assistant with a right-to-left interface, English interface headings, and Arabic or English study content. It processes text-based PDFs, audio and video recordings, and URLs supported by yt-dlp.

## Running on Windows

1. Install Python through [uv](https://docs.astral.sh/uv/getting-started/installation/) and install [Ollama](https://ollama.com/download/windows).
2. Open PowerShell and run `ollama pull qwen2.5:3b` once. If the model is already installed, simply start Ollama.
3. Open `Start.cmd` in the application folder. The browser opens at [http://127.0.0.1:8797](http://127.0.0.1:8797).
4. Keep the launch window open while studying and close it to stop the server.

The first launch requires an internet connection to download dependencies and, for audio recordings or microphone use, the small multilingual Whisper model. Once models and dependencies have been installed, local PDFs and media files can be processed offline. URL processing requires access to the hosting website.

For YouTube links, install a recent version of [Node.js](https://nodejs.org/) (such as version 24) or [Deno](https://deno.com/) to solve JavaScript challenges, then restart the app. yt-dlp uses its EJS package, installed with the dependencies, and can download official components when required.

## Study workflow

- Select one source. The app supports text-based PDFs with page references, common audio and video formats with timestamps after transcription, and supported media URLs.
- Each section produces a summary point, review question, and answer with separate source evidence. The reference displays actual Whisper timestamps or the PDF page and paragraph number when paragraph boundaries can be identified. Navigate between sections using the sidebar.
- Use the feedback button beneath a summary or question to request a rewrite. Add an optional reason in writing or record it using your microphone. Review the transcription, then confirm. The selected item is rephrased independently, preserving the original question answer, evidence, and other section content.
- Reveal the answer and original text when needed. Retry an individual section if generation fails.
- Optionally enable the camera during study. A repeated visible expression may prompt the user to review an item, with options to dismiss the suggestion or open the rewrite form. A live description of the visually estimated expression, such as a smile, frown, or neutral expression, appears below the camera preview. It also reports when the face is unclear or when multiple faces appear. Camera processing is limited to observable facial expressions and takes place locally in the browser without facial identity matching.
- Export the study session as a local JSON file. Generated study sessions are held in page memory, so save them before closing the page or starting a new session. Refreshing during source extraction attempts to resume monitoring the existing extraction job without downloading again. JSON session import is currently unavailable.

## Interactive review and appearance

- Dark mode is enabled by default. Switch between Light mode and Dark mode using the theme button. The preference is stored locally in the browser.
- Interface headings are in English. Section titles, summaries, questions, and answers use Arabic or English depending on the source language.
- Each question offers **Text Answer** and **Multiple Choice** modes. Exact textual answers are scored immediately. Other text answers are sent to Ollama for an estimated score from 0 to 100. The result displays the original evidence and model answer with concise feedback.
- Multiple-choice options are generated on demand once per question, with answers scored directly in the browser. Text-answer practice works without generating multiple-choice options.

## Processing progress and cancellation

- The interface shows the audio download stage, the transcribed portion and its duration, or PDF page extraction, followed by section generation progress.
- The Cancel Processing button stops the isolated media extraction worker and removes its temporary job directory. During section generation, cancellation stops the current section worker and prevents requests for subsequent sections. Ollama itself remains available on the machine.
- Only one extraction job can run at a time. Attempting to process the same YouTube video using a different URL format returns the existing active job identifier.
- If paragraph boundaries cannot be identified reliably in a PDF, the application displays the actual page number. Media timestamps are derived from real transcription segments.
- Generation uses bounded responses and Ollama streaming. If the model becomes unavailable or exceeds its response deadline, the application stops processing further sections. The remaining-time estimate is based on sections with successfully generated questions.

## Handling irregular extracted text

- The app preserves verbatim source evidence even when the model's quotation contains formatting variations.
- When a quotation cannot be matched exactly, the application uses the referenced original source passage or actual section range and labels it as a broader reference.
- If the model cannot produce a valid question and answer, the summary remains available and the user can regenerate the question alone.
- Pages with insufficient extracted text display an original excerpt and a clear message. PDF processing extracts embedded text, with scanned images requiring a separate OCR step.
- Retry remaining sections in one batch while preserving previously generated sections.

## Configuration and model replacement

Set environment variables before launching the application from PowerShell:

```powershell
$env:STUDY_CHAT_MODEL = "qwen2.5:3b"
$env:STUDY_OLLAMA_URL = "http://127.0.0.1:11434"
$env:STUDY_WHISPER_MODEL = "small"
$env:STUDY_PORT = "8797"
.\Start.cmd
```

Select an installed Ollama model from the interface. If you use a different server address, start that Ollama instance before launching the app.

Text generation is isolated in `provider.py`, through the `models()` and `complete(messages, schema, model)` interfaces. To add a future provider, implement these interfaces and return an instance from `get_provider()`. The `complete` method must return a JSON object matching the requested schema.

The `app.py` module handles source processing, quotation verification, and study-session generation, independently of the provider's network implementation. Whisper handles transcription separately. Each summary and question is linked directly to its original source section, so this version requires no embedding provider.

## Privacy and local processing

The server listens on loopback, and the default Ollama endpoint is local. Raw media files and temporary recordings are removed after processing. Camera images and face descriptors stay inside the browser.

If you explicitly configure an external generation provider, that server receives the text used for generation. Use local processing for sensitive PDFs and media, and avoid links that require account login.

## Current limitations

- Scanned PDFs require OCR beforehand.
- Video is processed through its audio track, so silent visual content is outside the current analysis.
- Transcription, summaries, and questions depend on the selected models and source quality. Original evidence and source text remain available for review.
- External video downloads depend on source availability and yt-dlp support.

## Component origins

- **study-rag-local**: page-based PDF extraction, source-linked evidence, and local Ollama integration.
- **audio-summarizer**: URL downloader and Whisper transcription modules (`downloader.py`, `transcriber.py`).
- **AI Product Feedback / Intibaa**: local face-api.js library and face detection and expression models, adapted for an optional study session. The library license is included in `static/LICENSE-face-api.txt`.
 
## License

The original project code and documentation are available under the [MIT License](LICENSE). The bundled third-party face-api.js components retain their own license and attribution in [static/LICENSE-face-api.txt](static/LICENSE-face-api.txt).
