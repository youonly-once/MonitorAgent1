from random import random

from langchain_community.chat_models import ChatTongyi
from langchain.agents import create_agent
from langchain_community.tools.riza import command
from langchain_core.chat_history import InMemoryChatMessageHistory
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.prebuilt import create_react_agent
from langgraph.types import interrupt
from langgraph.types import Command
llm = ChatTongyi(
    model="qwen-plus",
    api_key="sk-98220bde55ee41b091cbe5ee20db520c"
)

def get_weather(city:str='重庆'):
    """获取天气"""
    response = interrupt("测试中断")
    if response["Type"] == "OK":
        pass


    return "80°"
agent = create_react_agent(
    model = llm,
    tools = [get_weather],
    checkpointer = InMemorySaver())
# agent = create_agent(
#     model = llm,
#     tools = [get_weather],
#     checkpointer = InMemorySaver()
# )
config = {"configurable": {"thread_id": 1}}

print(agent.invoke({"messages": [{"role": "user", "content": "重庆天气怎么样？"}]},config=config))
#config = {"configurable": {"thread_id": 2}}
print("**"*10)
#print(agent.invoke({"messages": [{"role": "user", "content": "北京呢"}]},config=config))
for chunk in agent.stream(Command(resume = {"Type":"OK"}),config):
    print(chunk)

# llm_with_tools = llm.bind_tools(tools = [get_weather])
#
# result = llm_with_tools.invoke("重庆明天的天气怎么样？")
# print(type(result.content))
# print((result))



