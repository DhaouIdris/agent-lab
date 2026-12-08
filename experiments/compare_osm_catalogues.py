"""Read-only comparison of two local OSM place catalogues, with a small human review."""

import argparse
import hashlib
import html
import json
import math
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from experiments.compare_overture import distance_m
from experiments.place_catalog import norm


def load_catalogue(path):
    path = Path(path)
    if not path.is_file():
        raise ValueError(f'Catalogue does not exist: {path}')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as con:
        metadata = {key: json.loads(value) for key, value in con.execute('SELECT key,value FROM metadata')}
        if not metadata.get('source') or not metadata.get('file_sha256'):
            raise ValueError(f'Catalogue metadata is incomplete: {path}')
        con.row_factory = sqlite3.Row
        rows = [dict(row) for row in con.execute(
            'SELECT source_id,name,category,district,latitude,longitude FROM places')]
    if len({row['source_id'] for row in rows}) != len(rows):
        raise ValueError(f'Duplicate source IDs: {path}')
    return {row['source_id']: row for row in rows}, metadata


def valid_position(row):
    lat, lon = row['latitude'], row['longitude']
    return (type(lat) in (float, int) and type(lon) in (float, int)
            and math.isfinite(lat) and math.isfinite(lon)
            and -90 <= lat <= 90 and -180 <= lon <= 180)


def sample(ids, limit):
    # Spread the review over IDs without depending on SQLite row order.
    return sorted(ids, key=lambda x: (hashlib.sha256(x.encode()).digest(), x))[:limit]


def summarize(old_path, new_path, focus_ids=(), sample_limit=8):
    if not 1 <= sample_limit <= 30:
        raise ValueError('sample_limit must be between 1 and 30')
    old, old_meta = load_catalogue(old_path)
    new, new_meta = load_catalogue(new_path)
    common = old.keys() & new.keys()
    removed = old.keys() - new.keys()
    added = new.keys() - old.keys()
    category_changes = [source_id for source_id in common if old[source_id]['category'] != new[source_id]['category']]
    name_changes = [source_id for source_id in common if norm(old[source_id]['name']) != norm(new[source_id]['name'])]
    position_changes = []
    for source_id in common:
        if valid_position(old[source_id]) and valid_position(new[source_id]):
            a, b = old[source_id], new[source_id]
            metres = distance_m(a['latitude'], a['longitude'], b['latitude'], b['longitude'])
            if metres > 100:
                position_changes.append((source_id, round(metres)))
    position_changes.sort(key=lambda item: (-item[1], item[0]))
    selected = {
        'removed': sample(removed, sample_limit),
        'added': sample(added, sample_limit),
        'category_changed': sample(category_changes, sample_limit),
        'name_changed': sample(name_changes, sample_limit),
        'position_changed_over_100m': [source_id for source_id, _ in position_changes[:sample_limit]],
    }
    requested = list(dict.fromkeys(focus_ids))
    if len(requested) > 30 or any(not re.fullmatch(r'(node|way)/[0-9]+', source_id) for source_id in requested):
        raise ValueError('Use at most 30 OSM node/way focus IDs')
    selected['focus'] = requested
    distances = dict(position_changes)
    def evidence(source_id):
        previous, current = old.get(source_id), new.get(source_id)
        return {'source_id': source_id, 'old': previous, 'new': current,
                'movement_m': distances.get(source_id, 0) if previous and current else None}
    counts = lambda rows: dict(sorted(Counter(row['category'] for row in rows.values()).items()))
    return {
        'kind': 'development_osm_catalogue_review',
        'old': {'source': old_meta['source'], 'file_sha256': old_meta['file_sha256'],
                'source_published_update': old_meta.get('source_published_update'),
                'total': len(old), 'categories': counts(old),
                'missing_district': sum(not row['district'] for row in old.values()),
                'invalid_coordinates': sum(not valid_position(row) for row in old.values())},
        'new': {'source': new_meta['source'], 'file_sha256': new_meta['file_sha256'],
                'source_published_update': new_meta.get('source_published_update'),
                'total': len(new), 'categories': counts(new),
                'missing_district': sum(not row['district'] for row in new.values()),
                'invalid_coordinates': sum(not valid_position(row) for row in new.values())},
        'counts': {'same_osm_id': len(common), 'only_old': len(removed), 'only_new': len(added),
                   'category_changed': len(category_changes), 'normalized_name_changed': len(name_changes),
                   'position_changed_over_100m': len(position_changes)},
        'examples': {kind: [evidence(source_id) for source_id in ids] for kind, ids in selected.items()},
        'caveat': ('An ID absent from either extract does not prove a business opened or closed. '
                   'Movement can reflect geometry or tagging changes. Samples are for manual review; '
                   'neither source verifies current business activity, prices, hours or street addresses.')}


def render(report):
    def clean(value):
        return html.escape(str(value if value is not None else 'inconnue')).replace('|', '&#124;').replace('\n', ' ')
    lines = ['# Comparaison des catalogues OSM', '',
             'Échantillon de vérification, pas un verdict automatique sur les établissements.', '',
             '| Mesure | Ancien | Nouveau |', '| --- | ---: | ---: |']
    for key, label in [('total', 'Lieux'), ('missing_district', 'Sans localité enregistrée'),
                       ('invalid_coordinates', 'Coordonnées invalides')]:
        lines.append(f"| {label} | {report['old'][key]} | {report['new'][key]} |")
    for category in sorted(report['old']['categories'].keys() | report['new']['categories'].keys()):
        lines.append(f"| {clean(category)} | {report['old']['categories'].get(category, 0)} | {report['new']['categories'].get(category, 0)} |")
    lines += ['', '## Correspondances par ID OSM', '']
    for key, label in [('same_osm_id', 'Présents dans les deux'), ('only_old', 'Seulement dans l’ancien'),
                       ('only_new', 'Seulement dans le nouveau'), ('category_changed', 'Catégorie modifiée'),
                       ('normalized_name_changed', 'Nom modifié'),
                       ('position_changed_over_100m', 'Position déplacée de plus de 100 m')]:
        lines.append(f"- {label} : {report['counts'][key]}")
    labels = {'focus': 'Lieux choisis', 'removed': 'Seulement dans l’ancien',
              'added': 'Seulement dans le nouveau', 'category_changed': 'Catégorie modifiée',
              'name_changed': 'Nom modifié', 'position_changed_over_100m': 'Position déplacée de plus de 100 m'}
    for key, label in labels.items():
        entries = report['examples'][key]
        if not entries:
            continue
        lines += ['', f'## À vérifier : {label.lower()}', '']
        for item in entries:
            source_id = item['source_id']
            lines.append(f'- [{clean(source_id)}](https://www.openstreetmap.org/{source_id})'
                         + (f" — déplacement estimé {item['movement_m']} m" if item['movement_m'] else ''))
            for side, caption in [('old', 'Ancien'), ('new', 'Nouveau')]:
                place = item[side]
                lines.append(f"  - {caption} : " + (f"{clean(place['name'])} ({clean(place['category'])}) ; "
                                  f"localité : {clean(place['district'] or 'absente')}" if place else 'absent'))
    lines += ['', '## Provenance et limites', '',
              f"- Ancien : {clean(report['old']['source'])} ; SHA-256 {clean(report['old']['file_sha256'])} ; "
              f"mise à jour publiée : {clean(report['old']['source_published_update'])}.",
              f"- Nouveau : {clean(report['new']['source'])} ; SHA-256 {clean(report['new']['file_sha256'])} ; "
              f"mise à jour publiée : {clean(report['new']['source_published_update'])}.",
              '- Les exemples sont sélectionnés de façon déterministe ; ils ne représentent pas statistiquement la Côte d’Ivoire.',
              '- Un ID absent ne prouve pas une fermeture ; une position changée peut refléter la géométrie OSM.',
              '- Vérifier sur la carte les lieux choisis et les positions déplacées avant de changer la base du chatbot.', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--old-db', required=True)
    parser.add_argument('--new-db', required=True)
    parser.add_argument('--out-md', required=True)
    parser.add_argument('--out-json')
    parser.add_argument('--focus-id', action='append', default=[])
    parser.add_argument('--sample-limit', type=int, default=8)
    args = parser.parse_args()
    report = summarize(args.old_db, args.new_db, args.focus_id, args.sample_limit)
    Path(args.out_md).write_text(render(report), encoding='utf-8')
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'report_md': args.out_md, 'report_json': args.out_json,
                      'counts': report['counts']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
