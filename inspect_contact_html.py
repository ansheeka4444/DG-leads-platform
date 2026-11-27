
import requests
from bs4 import BeautifulSoup

url = "https://shop.amul.com/en/contact"

response = requests.get(
    url,
    headers={"User-Agent": "Mozilla/5.0"},
    timeout=20
)

soup = BeautifulSoup(response.text, "html.parser")

print("HTTP:", response.status_code)
print("HTML Length:", len(response.text))
print("Page Title:", soup.title.get_text(strip=True) if soup.title else "No title")

print("\n--- VISIBLE TEXT ---")
print(soup.get_text(" ", strip=True)[:2000])

print("\n--- SCRIPT SOURCES ---")
for script in soup.find_all("script", src=True):
    print(script["src"])

print("\n--- EMAIL / PHONE KEYWORDS ---")
for keyword in ["email", "phone", "contact", "support", "1800"]:
    print(keyword, ":", keyword.lower() in response.text.lower())
