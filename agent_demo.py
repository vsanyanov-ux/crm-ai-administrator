"""
Демонстрация работы ИИ-агента (Devin) — простой цикл Perceive → Decide → Act.

Этот скрипт моделирует базовый цикл работы агента:
1. Восприятие (Perceive) — агент получает задачу и анализирует окружение.
2. Решение (Decide) — агент планирует последовательность действий.
3. Действие (Act) — агент выполняет действия и сообщает результат.

Запуск: python agent_demo.py
"""

import time
from dataclasses import dataclass, field


@dataclass
class Tool:
    name: str
    description: str

    def execute(self, params: str) -> str:
        return f"[{self.name}] выполнено: {params}"


@dataclass
class AgentState:
    task: str = ""
    plan: list[str] = field(default_factory=list)
    completed: list[str] = field(default_factory=list)
    observations: list[str] = field(default_factory=list)


class SimpleAgent:
    """Простой агент с циклом Perceive → Decide → Act."""

    def __init__(self, name: str):
        self.name = name
        self.state = AgentState()
        self.tools: dict[str, Tool] = {
            "search": Tool("search", "Поиск в кодовой базе"),
            "edit": Tool("edit", "Редактирование файлов"),
            "shell": Tool("shell", "Выполнение команд в терминале"),
            "communicate": Tool("communicate", "Связь с пользователем"),
        }

    def perceive(self, task: str) -> list[str]:
        """Фаза восприятия: анализ задачи и окружения."""
        self.state.task = task
        observations = [
            f"Получена задача: '{task}'",
            f"Доступные инструменты: {list(self.tools.keys())}",
            "Среда: Python-проект с FastAPI и интеграциями CRM",
        ]
        self.state.observations = observations
        return observations

    def decide(self) -> list[str]:
        """Фаза решения: формирование плана действий."""
        plan = [
            "Исследовать структуру проекта (search)",
            "Определить точки интеграции (search)",
            "Внести изменения в код (edit)",
            "Проверить результат (shell)",
            "Сообщить пользователю о завершении (communicate)",
        ]
        self.state.plan = plan
        return plan

    def act(self) -> list[str]:
        """Фаза действий: выполнение плана по шагам."""
        results = []
        tool_sequence = ["search", "search", "edit", "shell", "communicate"]

        for step, tool_name in zip(self.state.plan, tool_sequence):
            tool = self.tools[tool_name]
            result = tool.execute(step)
            results.append(result)
            self.state.completed.append(step)
            time.sleep(0.3)  # имитация работы

        return results

    def run(self, task: str) -> None:
        """Запуск полного цикла агента."""
        print(f"{'=' * 60}")
        print(f"  Агент: {self.name}")
        print(f"{'=' * 60}\n")

        # Perceive
        print("🔍 ФАЗА 1: Восприятие (Perceive)")
        print("-" * 40)
        for obs in self.perceive(task):
            print(f"  • {obs}")
        print()

        # Decide
        print("🧠 ФАЗА 2: Решение (Decide)")
        print("-" * 40)
        plan = self.decide()
        for i, step in enumerate(plan, 1):
            print(f"  {i}. {step}")
        print()

        # Act
        print("⚡ ФАЗА 3: Действие (Act)")
        print("-" * 40)
        results = self.act()
        for result in results:
            print(f"  ✓ {result}")
        print()

        # Summary
        print("📋 ИТОГ")
        print("-" * 40)
        print(f"  Задача: {self.state.task}")
        print(f"  Выполнено шагов: {len(self.state.completed)}/{len(self.state.plan)}")
        print(f"  Статус: ЗАВЕРШЕНО")
        print(f"{'=' * 60}")


def main():
    agent = SimpleAgent(name="Devin")
    agent.run(task="Добавить обработку нового типа заказов в CRM-систему")


if __name__ == "__main__":
    main()
