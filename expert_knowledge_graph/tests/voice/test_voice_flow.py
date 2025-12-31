import requests
import base64
import json

# Configuration (Update after deployment)
API_URL = "https://your-api-id.execute-api.us-east-1.amazonaws.com/prod/voice-search"
SAMPLE_AUDIO_PATH = "../voice_samples/query_saas_cfo.mp3" # You need to record this file

def test_voice_search():
    # 1. Read Audio
    try:
        with open(SAMPLE_AUDIO_PATH, "rb") as f:
            audio_bytes = f.read()
    except FileNotFoundError:
        print("Please record a sample mp3 and place it in tests/voice_samples/")
        return

    # 2. Encode
    audio_b64 = base64.b64encode(audio_bytes).decode('utf-8')

    # 3. Send Request
    payload = {"audio_base64": audio_b64}
    
    print(f"Sending {len(audio_bytes)} bytes to Voice API...")
    response = requests.post(API_URL, json=payload)
    
    # 4. Analyze Response
    if response.status_code == 200:
        data = response.json()
        print("\n✅ Success!")
        print(f"Spoken: '{data['voice_meta']['transcript_raw']}'")
        print(f"Cleaned: '{data['voice_meta']['transcript_clean']}'")
        print(f"Found {len(data['candidates'])} candidates.")
        if data['candidates']:
            print(f"Top Hit: {data['candidates'][0]['name']}")
    else:
        print(f"❌ Failed: {response.text}")

if __name__ == "__main__":
    test_voice_search()