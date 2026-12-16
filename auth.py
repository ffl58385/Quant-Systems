import hmac

def verify(entered, expected):
    return isinstance(expected,str) and bool(expected) and hmac.compare_digest(entered.encode(), expected.encode())
