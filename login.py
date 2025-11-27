from kiteconnect import KiteConnect

api_key = "39zuc69r4p0vecx6"
api_secret = "izxwrgs0mvj4313i3cwo69yv040yktbk"

kite = KiteConnect(api_key=api_key)
# print(kite.login_url())  # Open this URL and get the request_token

# After login, get request_token and use it to generate access_token:
data = kite.generate_session("I8IC22kT1XYbeLvB9ha0ma4uXMAhdM0k", api_secret=api_secret)
print(data["access_token"])
kite.set_access_token(data["access_token"])

TBVDhWGepvJ6xMnVwlalva6d6DCgmJXj