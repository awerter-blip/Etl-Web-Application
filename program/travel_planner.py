import streamlit as st
import json
import os
import requests
import re
import time
from functools import lru_cache
from openai import OpenAI
#from groq import Groq
from geopy.geocoders import Nominatim
from geopy.distance import geodesic

# Initialize Geolocator API
geolocator = Nominatim(
    user_agent="travel_planner",
    timeout=10
)

# Initialize OpenAI API
client = OpenAI(
    api_key=st.secrets["OPENAI_API_KEY"],
    base_url="https://api.openai.com/v1"
)

# Collect Address and calculate the distance

def get_address(place_name):
    if not place_name or not place_name.strip():
        print("Üres helynév!")
        return None

    try:
        location = geolocator.geocode(
            place_name,
            exactly_one=True,
            timeout=10
        )

        if location is None:
            print(f"Nem található hely: {place_name}")
            return None

        return {
            "address": location.address,
            "latitude": location.latitude,
            "longitude": location.longitude
        }

    except Exception as e:
        print(f"Geocoding hiba ({place_name}): {e}")
        return None

     
def get_distance(hotel_address, place_address):
    loc1 = geolocator.geocode(hotel_address)
    loc2 = geolocator.geocode(place_address)

    if not loc1 or not loc2:
        return None

    url = (
        "https://router.project-osrm.org/route/v1/driving/"
        f"{loc1.longitude},{loc1.latitude};"
        f"{loc2.longitude},{loc2.latitude}"
        "?overview=false"
    )

    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()

        data = response.json()

        if not data.get("routes"):
            return None

        distance_m = data["routes"][0]["distance"]
        distance_km = round(distance_m / 1000, 2)

        return distance_km

    except Exception as e:
        print(f"Distance calculation error: {e}")
        return None
    
### Generate the Prompts### 


# Generate the list of Tips

def generate_ideas_prompt(hotel,hotel_address,start_time,end_time,travel_mode, preferences,days, places_per_day, max_time_per_visit, max_km, language, tips_format):
    prompt = f"""
    You are a travel Agent.
    Collect tips for Place visit.
    You are at the { hotel}, {hotel_address}.
    The User wants to visit {preferences}.
    The Name of the Place should be in {language}.
    Be aware of the Location. Do not provide irrelevant Tips.
    
    <required>
    Return only the Name of the Place together with the address.
    Provide Maximum 100 places.
    Json format: {tips_format}
    </required>
    
    """
    return prompt
# Generate description
def generate_description_prompt(place, address, language):
    prompt = f"""
                You are an expert travel guide and tourism writer.

                Write a travel description in {language}.
                
                Place:
                {place}

                Address:
                {address}

                Rules:
                - Return ONLY the final description text.
                - Do NOT include your reasoning.
                - Do NOT output <think> tags.
                - Do NOT use Markdown.
                - Do NOT use headings.
                - Do NOT use bullet points.
                - Do NOT include labels like "Description:".

                Content requirements:
                - Length: 120-180 words.
                - Start with an engaging introduction of the place.
                - Explain its historical or cultural importance.
                - Describe the atmosphere and main attractions.
                - Include useful visitor information.
                - Mention the best visiting time if relevant.
                - Mention local food, traditions, or interesting facts when appropriate.
                - Include the official website URL at the end if available. Do not provide invalid website URLs.
                - Finish with an inviting sentence encouraging a visit.
                """
    
    return prompt
    
def generate_final_prompt(start_time,end_time,days, places_per_day, max_time_per_visit, max_km, language, tip_json):
    prompt = f"""
    You are an expert travel planner.

    Create a travel plan using only the locations provided in the following dataset:

    {tip_json}

    Requirements:
    1. Filter the dataset before creating the itinerary.
    2. Consider the ratings of the Places.
    3. Include only places whose distance is less than or equal to {max_km} km from the starting location.
    4. Do not include any place outside the {max_km} km radius.
    5. Create exactly {days} day(s).
    6. Include exactly {places_per_day} place(s) per day whenever possible.
    7. Maximum visit duration for a single place is {max_time_per_visit} minutes.
    8. Create a realistic schedule between {start_time} and {end_time}.
    9. All place names must come from the provided dataset.
    10. Return ONLY valid JSON. Do not add explanations, markdown, comments, or text before or after the JSON.
    11. The response must strictly follow the JSON schema below.

    Language: {language}

    Required JSON structure:
    {{
      "trip": [
        {{
          "day": 1,
          "places": [
            {{
              "name": "Name of the Place",
              "address": "Address of the Place",
              "start": "{start_time}",
              "end": "{end_time}",
              "estimated_visit_minutes": {max_time_per_visit},
              "distance": 4.34
            }}
          ]
        }}
      ]
    }}

    Output rules:
    - The output must be valid JSON.
    - The root object must contain only the "trip" property.
    - Each day must contain a "places" array.
    - Every place must contain:
      - name
      - start
      - end
      - estimated_visit_minutes
    - Do not invent fields that are not present in the schema.
    - Only include places where distance_km <= {max_km}.
    """
    return prompt

# Collect Wikipedia Thumbnails
def get_wiki_image(title):
    url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}"
    headers = {
    "User-Agent": "TravelTipsBot/1.0 (https://example.com; werter.attila@gmail.com)"
    }
    #print(url)
    r = requests.get(url, headers=headers)

    if r.status_code != 200:
        return None

    data = r.json()

    if "originalimage" in data:
        return data["originalimage"]["source"]

    if "thumbnail" in data:
        return data["thumbnail"]["source"]

# Calling OpenAI Response
def get_completion(prompt, system_prompt="You are a helpful Travel Agent assistant.", json_mode=False):
    response = client.chat.completions.create(
        #model="gpt-4o",
        model="gpt-6-luna",
        messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": prompt}],
        response_format={"type": "json_object"} if json_mode else None
    )
    return response.choices[0].message.content
    
def main(hotel,
start_time,
end_time,
travel_mode,
preferences,
days,
places_per_day,
max_time_per_visit,
max_km,
language): 
    
    # Start
    # Hotel Start Point
    hotel_data = get_address(hotel)
    if hotel_data is None:
        raise ValueError(
            f"Nem sikerült meghatározni a szálloda helyét: {hotel_name}")

    hotel_address = hotel_data["address"]
    hotel_lat = hotel_data["latitude"]
    hotel_lon = hotel_data["longitude"]



    # Collect Ideas
    tips_format = {"places": [{"Name": "Name of the Visited Place", "address": "Address of the Visited Place"}]}
    tips = generate_ideas_prompt(hotel,hotel_address,start_time,end_time,travel_mode, preferences,days, places_per_day, max_time_per_visit, max_km, language, tips_format)
    tips_result = get_completion(tips, json_mode=True)
    #print(tips_result)
    tip_json = json.loads(tips_result)

    # Collect addresses and distances for each places

    for tip in tip_json["places"]:
        location = geolocator.geocode(tip["address"])
        
        if location is not None:
            tip["lat"] = location.latitude
            tip["lon"] = location.longitude
        
            tip["distance"] = geodesic(
            (hotel_lat, hotel_lon),
            (tip["lat"], tip["lon"])
            ).km
        
        time.sleep(1)



# Retrieve the Final Result together with the description

    final_prompt = generate_final_prompt(start_time,end_time,days, places_per_day, max_time_per_visit, max_km, language, tip_json)

    result = get_completion(final_prompt, json_mode=True)
    trip = json.loads(result)

    for day in trip["trip"]:

        for place in day["places"]:
      
            place["image"] = get_wiki_image(place["name"])
                    
            description_prompt = generate_description_prompt(place["name"], place["address"], language)
            place["description"] = get_completion(description_prompt)
                    


    return trip




