import requests


def fetch(url):
    response = requests.get(url, timeout=10)
    return response.text
