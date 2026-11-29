import sqlite3
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection


class Command(BaseCommand):
    help = 'Create and integrity-check a non-overwriting SQLite database backup.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--output',
            required=True,
            help='Destination path for the new SQLite backup file.',
        )

    def handle(self, *args, **options):
        if connection.vendor != 'sqlite':
            raise CommandError('Cette commande ne prend en charge que SQLite.')

        source_path = Path(connection.settings_dict['NAME']).resolve()
        output_path = Path(options['output']).expanduser().resolve()
        if output_path == source_path:
            raise CommandError('La sauvegarde ne peut pas remplacer la base active.')
        if not output_path.parent.is_dir():
            raise CommandError('Le dossier de destination doit déjà exister.')

        connection.ensure_connection()
        backup_connection = None
        try:
            with output_path.open('xb'):
                pass
        except FileExistsError as exc:
            raise CommandError(f'Le fichier existe déjà : {output_path}') from exc
        except OSError as exc:
            raise CommandError(f'Impossible de créer le fichier de sauvegarde : {exc}') from exc

        try:
            backup_connection = sqlite3.connect(output_path)
        except sqlite3.Error as exc:
            try:
                output_path.unlink()
            except OSError as cleanup_error:
                raise CommandError(
                    f'Échec de création ({exc}) et impossible de supprimer la copie vide '
                    f'({cleanup_error}).'
                ) from cleanup_error
            raise CommandError(f'Échec de création de la sauvegarde : {exc}') from exc

        try:
            connection.connection.backup(backup_connection)
            integrity = backup_connection.execute('PRAGMA integrity_check').fetchone()
            if not integrity or integrity[0] != 'ok':
                raise sqlite3.DatabaseError(
                    f'La vérification SQLite a échoué : {integrity!r}'
                )
        except sqlite3.Error as exc:
            backup_connection.close()
            try:
                output_path.unlink()
            except OSError as cleanup_error:
                raise CommandError(
                    f'Échec de sauvegarde ({exc}) et impossible de supprimer la copie incomplète '
                    f'({cleanup_error}).'
                ) from cleanup_error
            raise CommandError(f'Échec de la sauvegarde : {exc}') from exc
        else:
            backup_connection.close()

        self.stdout.write(self.style.SUCCESS(f'Sauvegarde SQLite vérifiée : {output_path}'))
