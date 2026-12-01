import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from acdh_tei_pyutils.tei import TeiReader
from lxml import etree as ET

from src import enrich_listperson as enrich


class EnrichPersonTests(unittest.TestCase):
    def test_events_use_matching_related_and_index_places(self):
        person = ET.fromstring(f'<person xmlns="{enrich.TEI[1:-1]}"/>')
        place = ET.fromstring(
            f'<place xmlns="{enrich.TEI[1:-1]}" xml:id="local">'
            '<location><geo>1 2</geo></location><idno type="GND">2</idno></place>'
        )
        record = {
            "dateOfBirth": ["1900"],
            "placeOfBirth": [
                {"id": "https://d-nb.info/gnd/1", "label": "First"},
                {"id": "https://d-nb.info/gnd/2", "label": "Second"},
            ],
            "pylobid_born": {
                "id": "https://d-nb.info/gnd/1",
                "hasGeometry": [{"asWKT": ["Point ( +006.787219 +050.660569 )"]}],
            },
            "gender": [{"id": "gender", "label": "Gender"}],
            "professionOrOccupation": [{"id": "job", "label": "Job"}],
        }
        places = enrich.PlaceIndex(SimpleNamespace(any_xpath=lambda _: [place]))
        enrich.enrich_person(person, record, places)
        birth = person.find(f"{enrich.TEI}birth")
        self.assertEqual(birth.find(f"{enrich.TEI}date").get("when-iso"), "1900")
        settlements = birth.findall(f"{enrich.TEI}settlement")
        self.assertEqual(settlements[0].get("key"), "#kab-place-first")
        self.assertEqual(
            settlements[0].findtext(f"{enrich.TEI}location/{enrich.TEI}geo"),
            "50.660569 6.787219",
        )
        self.assertEqual(settlements[1].get("key"), "#local")
        self.assertEqual(
            settlements[1].findtext(f"{enrich.TEI}location/{enrich.TEI}geo"), "1 2"
        )
        self.assertIsNone(person.find(f"{enrich.TEI}death"))
        self.assertEqual(person.find(f"{enrich.TEI}sex").get("value"), "gender")
        self.assertEqual(person.find(f"{enrich.TEI}occupation").text, "Job")

    def test_main_preserves_people_fetches_missing_and_is_repeatable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "persons.xml"
            places = root / "places.xml"
            output = root / "enriched.xml"
            cache = root / "gnd.json"
            source.write_text(
                f'<TEI xmlns="{enrich.TEI[1:-1]}"><listPerson>'
                '<person xml:id="one"><persName>A</persName>'
                '<idno type="GND">123</idno></person>'
                '<person xml:id="two"><persName>B</persName></person>'
                "</listPerson></TEI>",
                encoding="utf-8",
            )
            places.write_text(
                f'<TEI xmlns="{enrich.TEI[1:-1]}"><listPlace/></TEI>', encoding="utf-8"
            )
            cache.write_text("{}", encoding="utf-8")
            fetched = {"dateOfBirth": ["1900"]}
            with (
                patch.object(enrich, "listperson", str(source)),
                patch.object(enrich, "listplace", str(places)),
                patch.object(enrich, "enriched_list_person", str(output)),
                patch.object(enrich, "gnd_data", str(cache)),
                patch.object(enrich.pl, "PyLobidPerson") as fetch,
            ):
                fetch.return_value.ent_dict = fetched
                enrich.main()
                first = output.read_bytes()
                enrich.main()
                self.assertEqual(output.read_bytes(), first)
                fetch.assert_called_once_with("123", fetch_related=True)
            self.assertEqual(
                json.loads(cache.read_text(encoding="utf-8")), {"one": fetched}
            )
            doc = ET.parse(str(output))
            people = doc.findall(f".//{enrich.TEI}person")
            self.assertEqual(len(people), 2)
            self.assertEqual(people[1].findtext(f"{enrich.TEI}persName"), "B")
            self.assertIsNone(people[1].find(f"{enrich.TEI}birth"))

    def test_unsupported_geometry_has_no_coordinates_without_fallback(self):
        with self.assertLogs(enrich.logger, level="WARNING"):
            result = enrich.coordinates(
                {"hasGeometry": [{"asWKT": ["Polygon ((0 0))"]}]}, None
            )
        self.assertIsNone(result)

    def test_generated_place_keys_reuse_ids_and_avoid_slug_collisions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "places.xml"
            path.write_text(
                f'<TEI xmlns="{enrich.TEI[1:-1]}"><listPlace>'
                '<place xml:id="kab-place-zurich"/><place xml:id="known">'
                '<idno type="GND">10</idno></place></listPlace></TEI>',
                encoding="utf-8",
            )
            places = enrich.PlaceIndex(TeiReader(str(path)))
            self.assertEqual(
                places.resolve("https://d-nb.info/gnd/10", "Known")[1], "known"
            )
            self.assertEqual(
                places.resolve("https://d-nb.info/gnd/1", "Zürich")[1],
                "kab-place-zurich-2",
            )
            self.assertEqual(
                places.resolve("1", "Different label")[1], "kab-place-zurich-2"
            )
            self.assertEqual(places.resolve("2", "Zurich")[1], "kab-place-zurich-3")
            self.assertEqual(places.resolve("3", "!!!")[1], "kab-place-3")


if __name__ == "__main__":
    unittest.main()
