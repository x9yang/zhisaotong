from agent.supervisor import Supervisor


class ReactAgent:
    def __init__(self):
        self.supervisor = Supervisor()

    def execute_stream(self, query: str, context: dict = None, thread_id: str = "default"):
        yield from self.supervisor.execute_stream(query, context=context, thread_id=thread_id)


if __name__ == '__main__':
    agent = ReactAgent()

    for chunk in agent.execute_stream("给我生成我的使用报告"):
        print(chunk, end="", flush=True)
