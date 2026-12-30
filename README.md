# AI Architect Interview

You type a question. You get a short video that answers it.

## Set it up

You need `uv`, `espeak` and `ffmpeg`. `uv` gets Python and everything else for you.

```
sudo apt install espeak ffmpeg
curl -LsSf https://astral.sh/uv/install.sh | sh
uv sync
cp -n .env.example .env
```

## Make a video

Try an example. It is free and needs no key:

```
uv run src/main.py --transcript examples/url_shortener/transcript.yaml
```

Ask your own question. Put your OpenAI key in `.env` first:

```
uv run src/main.py "Design a chat app"
```

Your video is in the `output` folder. It is called `video.mp4`.

## Change the words

1. Open `transcript.yaml` next to your video.
2. Change the words.
3. Run the same command with `--transcript` and the path to that file.

## Pick a voice

Open `.env` and set `ENVIRONMENT`:

- `DEV` is a free robot voice.
- `PROD` is a nicer voice from ElevenLabs. It needs a key.

## Is it true?

The AI reads web pages and checks every fact. If it is not sure enough, it stops and makes no video. The reason is in `error.yaml`.

## Test how good the designs are

This gives the AI real interview questions and scores its answers. The scores come from a free practice tool, the [SystemDesign Simulator](https://github.com/saakshigupta2002/system-design). [Promptfoo](https://www.promptfoo.dev) runs the test. You need Node.js 22.22 or newer.

Set it up once:

```
uv run eval/evaluate.py setup
```

Check that the test itself works. It is free and needs no key:

```
uv run eval/evaluate.py check
```

Ask the AI five questions and score the answers. This needs your OpenAI key and costs money:

```
uv run eval/evaluate.py run
```

- To pick your own questions, add their names: `run netflix todo-app`. To see all names, use `list`.
- To score the simulator's own answers, use `run --reference`. It is free.
- To see the last report in a browser, use `view`.

**What the score means:** 51 or more out of 100 is a pass. You also see a score for each topic, what is too slow or too small, and what to fix. The AI never sees the simulator's own answers.

**Good to know:** the drawing does not say how many copies of each box to run. So the "traffic" check fails for every design, even the simulator's own. It does not decide who passes.

## Thank you

The `PROD` voice is made by [elevenlabs.io](https://elevenlabs.io). If you share a video with that voice, put "elevenlabs.io" in its title.
