import json
import logging
import os
import re
import unicodedata
from decimal import Decimal

import lxml.etree as ET
from acdh_tei_pyutils.tei import TeiReader
from acdh_tei_pyutils.utils import any_xpath, get_xmlid
from pylobid import pylobid as pl
from tqdm import tqdm

listperson = os.path.join("data", "indices", "listperson.xml")
listplace = os.path.join("data", "indices", "listplace.xml")
enriched_list_person = os.path.join("data", "indices", "enriched_listperson.xml")
gnd_data = os.path.join("gnd_data", "gnd.json")

TEI = "{http://www.tei-c.org/ns/1.0}"
logger = logging.getLogger(__name__)
POINT = re.compile(
    r"Point\s*\(\s*([+-]?\d+(?:\.\d+)?)\s+([+-]?\d+(?:\.\d+)?)\s*\)",
    re.IGNORECASE,
)


def gnd_number(value):
    return value.strip().rstrip("/").rsplit("/", 1)[-1]


class PlaceIndex:
    def __init__(self, doc):
        self.places = {}
        self.keys = {}
        self.used_keys = set()
        for place in doc.any_xpath(".//tei:listPlace/tei:place"):
            xml_id = get_xmlid(place)
            if xml_id:
                self.used_keys.add(xml_id)
            for idno in any_xpath(place, "./tei:idno[@type='GND']"):
                identifier = gnd_number(idno.text)
                if identifier in self.places:
                    raise ValueError(f"Duplicate place GND identifier: {identifier}")
                self.places[identifier] = place

    def resolve(self, identifier, label):
        number = gnd_number(identifier)
        place = self.places.get(number)
        if place is not None:
            return place, get_xmlid(place)
        if number not in self.keys:
            normalized = unicodedata.normalize("NFKD", label.casefold())
            normalized = "".join(c for c in normalized if not unicodedata.combining(c))
            slug = re.sub(r"[\W_]+", "-", normalized).strip("-")
            base = f"kab-place-{slug or number}"
            key = base
            suffix = 2
            while key in self.used_keys:
                key = f"{base}-{suffix}"
                suffix += 1
            self.keys[number] = key
            self.used_keys.add(key)
        return None, self.keys[number]


def coordinates(related, place):
    for geometry in related.get("hasGeometry", []):
        for wkt in geometry.get("asWKT", []):
            point = POINT.fullmatch(wkt)
            if point:
                longitude, latitude = point.groups()
                return f"{Decimal(latitude)} {Decimal(longitude)}"
            logger.warning("Unsupported place geometry: %s", wkt)
    if place is not None:
        geo = any_xpath(place, "./tei:location/tei:geo")
        if geo and geo[0].text:
            return geo[0].text.strip()
    return None


def add_event(person, record, places, event, date_field, place_field, related_field):
    dates = record.get(date_field, [])
    event_places = record.get(place_field, [])
    if not dates and not event_places:
        return
    node = ET.SubElement(person, f"{TEI}{event}")
    for value in dates:
        date = ET.SubElement(node, f"{TEI}date", {"when-iso": value})
        date.text = value
    related = record.get(related_field, {})
    for item in event_places:
        identifier = item["id"]
        place, key = places.resolve(identifier, item["label"])
        settlement = ET.SubElement(node, f"{TEI}settlement", {"key": f"#{key}"})
        name = ET.SubElement(settlement, f"{TEI}placeName", {"type": "pref"})
        name.text = item["label"]
        # pylobid resolves only one related place, even when several are listed.
        details = related if related.get("id") == identifier else {}
        geo = coordinates(details, place)
        if geo:
            location = ET.SubElement(settlement, f"{TEI}location")
            ET.SubElement(location, f"{TEI}geo").text = geo
        ET.SubElement(settlement, f"{TEI}idno", {"type": "GND"}).text = identifier


def enrich_person(person, record, places):
    add_event(
        person, record, places, "birth", "dateOfBirth", "placeOfBirth", "pylobid_born"
    )
    add_event(
        person, record, places, "death", "dateOfDeath", "placeOfDeath", "pylobid_died"
    )
    for gender in record.get("gender", []):
        sex = ET.SubElement(person, f"{TEI}sex", {"value": gender["id"]})
        sex.text = gender["label"]
    for profession in record.get("professionOrOccupation", []):
        occupation = ET.SubElement(
            person, f"{TEI}occupation", {"key": profession["id"]}
        )
        occupation.text = profession["label"]
    for depiction in record.get("depiction", []):
        figure = ET.SubElement(person, f"{TEI}figure")
        ET.SubElement(figure, f"{TEI}ab", {"type": "publisher"}).text = depiction[
            "publisher"
        ]
        ET.SubElement(figure, f"{TEI}graphic", {"url": depiction["thumbnail"]})


def main():
    with open(gnd_data, "r", encoding="utf-8") as fp:
        data = json.load(fp)

    doc = TeiReader(listperson)
    places = PlaceIndex(TeiReader(listplace))
    cache_changed = False
    for person in tqdm(doc.any_xpath(".//tei:person[./tei:idno[@type='GND']]")):
        identifier = any_xpath(person, "./tei:idno[@type='GND']")[0].text
        xml_id = get_xmlid(person)
        if xml_id not in data:
            data[xml_id] = pl.PyLobidPerson(identifier, fetch_related=True).ent_dict
            cache_changed = True
        enrich_person(person, data[xml_id], places)

    if cache_changed:
        with open(gnd_data, "w", encoding="utf-8") as fp:
            json.dump(data, fp, ensure_ascii=False, indent=2)

    ET.indent(doc.tree.getroot(), space="    ")
    doc.tree_to_file(enriched_list_person)


if __name__ == "__main__":
    main()
