import pytest

from app.config import Settings
from .fakes import FakeLLM, MockTools, make_fake_claude


@pytest.fixture
def llm():
    s = FakeLLM()
    yield s
    s.close()


@pytest.fixture
def tools():
    s = MockTools()
    yield s
    s.close()


@pytest.fixture
def claude(tmp_path):
    return make_fake_claude(str(tmp_path))


@pytest.fixture
def make_settings(llm, tools, claude):
    def make(**over):
        base = dict(llm_base_url=llm.base_url, llm_api_key="test", llm_model="fake", llm_thinking=False,
                    llm_timeout=10, services={"SEARCH_TOOLS_URL": tools.url, "WIKI_TOOLS_URL": tools.url,
                                              "CALENDAR_URL": tools.url},
                    tool_user_id="user-1", calendar_token="test", claude_bin=claude[0], cloud_timeout=10,
                    max_steps=8, tool_timeout=5, language="de")
        base.update(over)
        return Settings(**base)
    return make
