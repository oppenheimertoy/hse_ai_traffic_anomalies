from collections import Counter

# порт-ответчик -> роль хоста
PORT_ROLES = {
    53: "dns",
    80: "web",
    443: "web",
    8080: "web",
    8443: "web",
    22: "mgmt",
    3389: "mgmt",
    25: "mail",
    465: "mail",
    587: "mail",
    143: "mail",
    993: "mail",
    3306: "db",
    5432: "db",
    1433: "db",
    6379: "db",
    27017: "db",
    9042: "db",
    21: "file",
    139: "file",
    445: "file",
    2049: "file",
}

# меньше — шум: единичный флоу на 443 ещё не делает хост web-сервером
MIN_FLOWS_FOR_ROLE = 5


def infer_role(responder_ports: Counter) -> str | None:
    """Роль = роль с наибольшим числом входящих флоу на знакомые порты."""
    votes: Counter = Counter()
    for port, n in responder_ports.items():
        role = PORT_ROLES.get(port)
        if role is not None:
            votes[role] += n
    if not votes:
        return None
    role, n = votes.most_common(1)[0]
    return role if n >= MIN_FLOWS_FOR_ROLE else None
