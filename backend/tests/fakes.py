def pick_agents(task):
    # Stands in for the model, for the simple tasks the tests use.
    words = {"review": "review", "debug": "find the cause", "docs": "document", "test_gen": "write tests"}
    return {"agents": [agent for agent, word in words.items() if word in task], "reason": "fake reason"}
