import requests
import re
from bs4 import BeautifulSoup

url = "https://shop.amul.com/en/contact"

headers = {
    "User-Agent": "DhampurGreenLeadBot/1.0"
}

response = requests.get(url, headers=headers, timeout=20)

print("HTTP Status:", response.status_code)
print("Final URL:", response.url)
print("Content Type:", response.headers.get("Content-Type"))

soup = BeautifulSoup(response.text, "html.parser")

print("\n--- EMAIL-LIKE TEXT ---")
emails = set(re.findall(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
    response.text
))
print(sorted(emails))

print("\n--- PHONE-LIKE TEXT ---")
phones = set(re.findall(
    r"\+?\d[\d\s().-]{7,}\d",
    soup.get_text(" ", strip=True)
))
print(sorted(phones)[:30])

print("\n--- MAILTO / TEL LINKS ---")
for link in soup.find_all("a", href=True):
    href = link["href"]
    if href.lower().startswith(("mailto:", "tel:")):
        print(href)

print("\n--- CONTACT-RELATED TEXT ---")
text = soup.get_text(" ", strip=True)

for keyword in ["contact", "customer care", "toll free", "email", "phone"]:
    matches = list(re.finditer(keyword, text, re.I))
    for match in matches[:3]:
        start = max(0, match.start() - 100)
        end = min(len(text), match.end() + 200)
        print(text[start:end])