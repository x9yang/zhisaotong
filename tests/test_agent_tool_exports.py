from agent.tools import agent_tools, weather_tools


def test_tool_facade_keeps_existing_names_after_tools_are_split():
    assert weather_tools.get_weather.name == "get_weather"
    assert weather_tools.get_user_location.name == "get_user_location"
    assert agent_tools.rag_summarize.name == "rag_summarize"
    assert agent_tools.get_weather is weather_tools.get_weather
    assert agent_tools.analyze_robot_image.name == "analyze_robot_image"
