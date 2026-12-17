"""Real Deep Agents runtime with a deterministic local test model."""

import unittest
from pathlib import Path

from app.agents.personal_skill import build_personal_skill_agent, personal_policy_tool


class SkillIntegrationTests(unittest.TestCase):
    def test_tool_and_agent(self):
        from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
        from langchain_core.messages import AIMessage, ToolMessage

        class ToolModel(FakeMessagesListChatModel):
            def bind_tools(self, tools, **kwargs):
                return self

        facts = {
            "owner_id": "a",
            "authorized_owner_id": "a",
            "agreement_id": "pass-a",
            "kind": "notice",
            "related": False,
        }
        self.assertEqual(personal_policy_tool(facts).invoke({})["decision"], "SILENT")
        model = ToolModel(
            responses=[
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "read_file",
                            "args": {"file_path": "/silence-policy/SKILL.md"},
                            "id": "call-skill",
                        }
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[{"name": "check_personal_policy", "args": {}, "id": "call-policy"}],
                ),
                AIMessage(content="조용히 확인했어요."),
            ]
        )
        root = Path(__file__).resolve().parents[2] / "skills"
        agent = build_personal_skill_agent(model, facts, root)
        result = agent.invoke({"messages": [{"role": "user", "content": "정책 확인"}]})
        tool_messages = [m for m in result["messages"] if isinstance(m, ToolMessage)]
        self.assertTrue(any("SILENT" in str(m.content) for m in tool_messages))
        self.assertTrue(
            any(
                m.tool_call_id == "call-skill" and "silence-policy" in str(m.content)
                for m in tool_messages
            )
        )
