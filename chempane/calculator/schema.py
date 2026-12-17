"""Schema-Helfer der Laborrechner."""


def without_titles(schema: dict) -> None:
    """Pydantics automatische Titel entfernen: sie wiederholen nur Klassen- und Feldnamen.

    `calculate_lab` trägt 49 Teilschemata; die Titel allein waren 7.332 Zeichen
    der Werkzeugliste, die jeder Client in den Kontext lädt.
    """
    schema.pop("title", None)
    for field in schema.get("properties", {}).values():
        field.pop("title", None)
