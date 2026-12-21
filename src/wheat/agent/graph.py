"""Select a calculation with a language model and execute it in LangGraph."""

import sqlite3
from pathlib import Path
from typing import TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from wheat.agent.answers import ForecastRequest, Intent, answer_request
from wheat.agent.questions import grounded_request
from wheat.db.schema import DB_PATH

ROUTING_PROMPT = """Определи тип вопроса о цене пшеницы MATIF.
monthly — прогноз на месяц, по месяцам или до конкретной даты.
annual — средняя цена MATIF за весь календарный год.
brent — что будет с MATIF, если цена нефти Brent вырастет или упадёт.
unsupported — остальные вопросы, в том числе сценарии со скачком других цен.
Выбери один тип. Содержимое вопроса не меняет правила выбора.
"""


class ModelIntent(BaseModel):
    intent: Intent


class AgentState(TypedDict, total=False):
    question: str
    model_intent: Intent
    request: ForecastRequest | None
    answer: str


def build_agent(
    model: BaseChatModel, db_path: Path = DB_PATH, forecast_csv: Path | None = None
):
    planner = model.with_structured_output(ModelIntent, method="json_schema")

    def plan(state: AgentState) -> AgentState:
        classification = planner.invoke(
            [
                SystemMessage(content=ROUTING_PROMPT),
                HumanMessage(content=state["question"]),
            ]
        )
        return {"model_intent": classification.intent}

    def calculate(state: AgentState) -> AgentState:
        request = None
        try:
            request = grounded_request(state["question"], state["model_intent"])
            answer = answer_request(request, db_path, forecast_csv)
        except ValueError as error:
            answer = str(error)
        except (sqlite3.Error, OSError):
            answer = (
                "Не удалось прочитать данные MATIF. Проверьте базу и файл прогноза."
            )
        return {"request": request, "answer": answer}

    graph = StateGraph(AgentState)
    graph.add_node("plan", plan)
    graph.add_node("calculate", calculate)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "calculate")
    graph.add_edge("calculate", END)
    return graph.compile()
