import anthropic
from dotenv import load_dotenv

load_dotenv()
MODEL = "claude-haiku-5-5"
client = anthropic.Anthropic()


def ask_llm(prompt, system=None, max_tokens=2048, schema=None):
    args = {
        "model": MODEL,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "user", "content": prompt},
        ],
    }
    if system is not None:
        args["system"] = system
    if schema is not None:
        args["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
    message = client.messages.create(**args)

    texts = []
    for block in message.content:
        if block.type == "text":
            texts.append(block.text)

    if message.stop_reason == "max_tokens":
        print(f"[경고] max_tokens({max_tokens})에 걸려 답이 잘렸음")

    print(f"[토큰] 입력 {message.usage.input_tokens} / 출력 {message.usage.output_tokens}")
    return "".join(texts)


if __name__ == "__main__":
    print(ask_llm("RAG를 한 문장으로 설명해 줘."))
    print("---")
    print(ask_llm("RAG를 자세히 설명해 줘.", max_tokens=20))
