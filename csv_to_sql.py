#!/usr/bin/env python3
"""Convert the cleaned Spotify CSV into a normalized PostgreSQL schema."""

import argparse
import csv
import sys
from pathlib import Path


DEFAULT_INPUT = Path(__file__).with_name("spotify_data clean.csv")
REQUIRED_COLUMNS = {
    "track_id", "track_name", "track_number", "track_popularity", "explicit",
    "artist_name", "artist_popularity", "artist_followers", "artist_genres",
    "album_id", "album_name", "album_release_date", "album_total_tracks",
    "album_type", "track_duration_min",
}


def identifier(value: str) -> str:
    """Accept simple PostgreSQL identifiers only; quote them in generated SQL."""
    if not value or not (value[0].isalpha() or value[0] == "_") or not all(
        char.isalnum() or char == "_" for char in value
    ):
        raise argparse.ArgumentTypeError("use letters, digits, and underscores for the table name")
    return '"' + value.replace('"', '""') + '"'


def literal(value: str, column: str) -> str:
    value = value.strip()
    if value == "":
        return "NULL"
    if column == "explicit":
        normalized = value.upper()
        if normalized not in {"TRUE", "FALSE"}:
            raise ValueError(f"expected TRUE/FALSE for explicit, got {value!r}")
        return normalized
    if column in {"track_number", "track_popularity", "artist_popularity", "artist_followers", "album_total_tracks"}:
        return str(int(value))
    if column == "track_duration_min":
        return str(float(value))
    return "'" + value.replace("'", "''") + "'"


def convert(source: Path, destination, table: str) -> None:
    # `table` is the root name; child tables get predictable names beneath it.
    root = table
    artists_table = identifier(f"{root}_artists")
    albums_table = identifier(f"{root}_albums")
    tracks_table = identifier(f"{root}_tracks")
    with source.open("r", newline="", encoding="utf-8-sig") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            raise ValueError("CSV is empty or has no header")
        missing = sorted(REQUIRED_COLUMNS.difference(reader.fieldnames))
        if missing:
            raise ValueError("CSV is missing required columns: " + ", ".join(missing))

        destination.write("BEGIN;\n")
        destination.write(f'''CREATE TABLE IF NOT EXISTS {artists_table} (
    artist_name TEXT PRIMARY KEY,
    artist_popularity INTEGER,
    artist_followers BIGINT,
    artist_genres TEXT
);

CREATE TABLE IF NOT EXISTS {albums_table} (
    album_id TEXT PRIMARY KEY,
    artist_name TEXT NOT NULL REFERENCES {artists_table}(artist_name),
    album_name TEXT,
    album_release_date TEXT,
    album_total_tracks INTEGER,
    album_type TEXT
);

CREATE TABLE IF NOT EXISTS {tracks_table} (
    track_id TEXT PRIMARY KEY,
    album_id TEXT REFERENCES {albums_table}(album_id),
    track_name TEXT NOT NULL,
    track_number INTEGER,
    track_popularity INTEGER,
    explicit BOOLEAN,
    track_duration_min NUMERIC(8, 2)
);

''')
        seen_artists = set()
        seen_albums = set()
        for line_number, row in enumerate(reader, start=2):
            try:
                artist_name = row["artist_name"].strip()
                if not artist_name:
                    raise ValueError("artist_name cannot be empty")
                album_id = row["album_id"].strip()
                track_id = row["track_id"].strip()
                if not track_id:
                    raise ValueError("track_id cannot be empty")

                if artist_name not in seen_artists:
                    artist_values = [literal(row[c], c) for c in
                                     ("artist_name", "artist_popularity", "artist_followers", "artist_genres")]
                    destination.write(
                        f"INSERT INTO {artists_table} (artist_name, artist_popularity, artist_followers, artist_genres) "
                        f"VALUES ({', '.join(artist_values)}) ON CONFLICT (artist_name) DO NOTHING;\n"
                    )
                    seen_artists.add(artist_name)

                if album_id and album_id not in seen_albums:
                    album_values = [literal(album_id, "album_id"),
                                    literal(artist_name, "artist_name")]
                    album_values.extend(literal(row[c], c) for c in
                                        ("album_name", "album_release_date", "album_total_tracks", "album_type"))
                    destination.write(
                        f"INSERT INTO {albums_table} (album_id, artist_name, album_name, album_release_date, album_total_tracks, album_type) "
                        f"VALUES ({', '.join(album_values)}) ON CONFLICT (album_id) DO NOTHING;\n"
                    )
                    seen_albums.add(album_id)

                track_values = [literal(track_id, "track_id"),
                                literal(album_id, "album_id"),
                                literal(row["track_name"], "track_name")]
                track_values.extend(literal(row[c], c) for c in
                                    ("track_number", "track_popularity", "explicit", "track_duration_min"))
            except (TypeError, ValueError) as error:
                raise ValueError(f"CSV row {line_number}: {error}") from error
            destination.write(
                f"INSERT INTO {tracks_table} (track_id, album_id, track_name, track_number, track_popularity, explicit, track_duration_min) "
                f"VALUES ({', '.join(track_values)}) ON CONFLICT (track_id) DO NOTHING;\n"
            )
        destination.write("\nCOMMIT;\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, default=DEFAULT_INPUT,
                        help=f"input CSV (default: {DEFAULT_INPUT.name})")
    parser.add_argument("-o", "--output", type=Path, default=Path("spotify_data.sql"),
                        help="output SQL file (default: spotify_data.sql); use - for stdout")
    parser.add_argument("-t", "--table", default="spotify_tracks", help="PostgreSQL table name")
    args = parser.parse_args()
    try:
        if str(args.output) == "-":
            convert(args.input, sys.stdout, args.table)
        else:
            with args.output.open("w", encoding="utf-8", newline="\n") as output:
                convert(args.input, output, args.table)
    except (OSError, ValueError, argparse.ArgumentTypeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
