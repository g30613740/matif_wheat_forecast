"""Run the MATIF question-answering agent with a local model or OpenRouter."""

import argparse
import json
import os
from pathlib import Path

from langchain_core.exceptions import OutputParserException
from langchain_openai import ChatOpenAI
from openai import APIConnectionError, APIStatusError, LengthFinishReasonError
from pydantic import ValidationError

from wheat.agent.graph import build_agent
from wheat.db.schema import DB_PATH
from wheat.models.factor_path import FORECAST_CSV


def configured_model() -> ChatOpenAI:
    base_url = os.getenv("WHEAT_LLM_BASE_URL")
    router_key = os.getenv("OPENROUTER_API_KEY")
    if base_url or not router_key:
        return ChatOpenAI(
            base_url=base_url or "http://127.0.0.1:11434/v1",
            api_key=os.getenv("WHEAT_LLM_API_KEY", "local"),
            model=os.getenv("WHEAT_LLM_MODEL", "llama3.2:1b"),
            temperature=0,
            max_tokens=256,
            timeout=90,
            max_retries=1,
        )
    model = os.getenv("OPENROUTER_MODEL")
    if not model:
        raise ValueError("Укажите модель в переменной OPENROUTER_MODEL.")
    return ChatOpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=router_key,
        model=model,
        temperature=0,
        max_tokens=256,
        timeout=90,
        max_retries=1,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", help="a single question in quotes")
    parser.add_argument(
        "--batch", type=Path, help="read one question per line and print JSONL"
    )
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--forecast", type=Path, default=FORECAST_CSV)
    args = parser.parse_args()
    if args.question is not None and args.batch is not None:
        parser.error("Передайте один вопрос или файл вопросов.")
    try:
        agent = build_agent(configured_model(), args.db, args.forecast)
        if args.batch is not None:
            for line in args.batch.read_text(encoding="utf-8").splitlines():
                if question := line.strip():
                    result = agent.invoke({"question": question})
                    request = result["request"]
                    print(
                        json.dumps(
                            {
                                "question": question,
                                "request": request.model_dump(exclude_none=True)
                                if request
                                else None,
                                "answer": result["answer"],
                            },
                            ensure_ascii=False,
                        ),
                        flush=True,
                    )
        elif args.question is not None:
            question = args.question.strip()
            if not question:
                parser.error("Введите вопрос о прогнозе MATIF.")
            print(agent.invoke({"question": question})["answer"])
        else:
            print("Агент прогноза MATIF. Для выхода введите пустую строку.")
            while True:
                question = input("Вопрос: ").strip()
                if not question:
                    break
                print(agent.invoke({"question": question})["answer"])
    except (EOFError, KeyboardInterrupt):
        print()
    except APIConnectionError:
        parser.error(
            "Языковая модель недоступна. Проверьте адрес и запуск сервера модели."
        )
    except APIStatusError as error:
        parser.error(
            f"Сервер языковой модели отклонил запрос (HTTP {error.status_code})."
        )
    except (OutputParserException, ValidationError, LengthFinishReasonError):
        parser.error("Языковая модель вернула запрос в неподдерживаемом формате.")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
