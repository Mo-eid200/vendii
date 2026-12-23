"""Operator CLI.

    vendii migrate                     apply database migrations
    vendii catalog publish [--all]     compile + publish category schemas
    vendii search reindex              rebuild the search read model
    vendii worker [--only relay,...]   run relay, consumers, periodic jobs
    vendii staff grant EMAIL ROLE      make a user staff (owner/admin/moderator/...)
    vendii media secure-originals      move old public originals and chat files out of the public path
    vendii dev seed                    demo users + listings for local development
"""

from __future__ import annotations

import asyncio
import subprocess
import sys
from pathlib import Path

import click

from vendii.config import get_settings

BACKEND = Path(__file__).resolve().parents[2]


@click.group()
def main() -> None:
    pass


@main.command()
@click.option("--revision", default="head")
@click.option("--publish/--no-publish", default=True, help="Recompile category schemas after upgrading.")
def migrate(revision: str, publish: bool) -> None:
    """Run Alembic migrations, then recompile category schemas (catalog migrations change forms and filters)."""
    code = subprocess.call(["alembic", "-c", str(BACKEND / "alembic.ini"), "upgrade", revision],  # noqa: S603, S607
                           cwd=BACKEND)
    if code != 0 or not publish:
        sys.exit(code)

    async def run() -> None:
        from vendii.core import db
        from vendii.modules.catalog.service import publish_all_safe

        db.init_engine(get_settings())
        async with db.transaction() as conn:
            out = await publish_all_safe(conn, None)
        await db.dispose_engine()
        for path, version in out["published"].items():
            click.echo(f"published {path:55s} v{version}")
        for path, err in out["errors"].items():
            click.echo(f"NOT published {path}: {err}", err=True)

    asyncio.run(run())


@main.group()
def catalog() -> None:
    pass


@catalog.command("publish")
@click.option("--all", "all_", is_flag=True, default=True)
def catalog_publish(all_: bool) -> None:
    async def run() -> None:
        from vendii.core import db
        from vendii.modules.catalog.service import publish_all

        db.init_engine(get_settings())
        async with db.transaction() as conn:
            for path, version in (await publish_all(conn, None)).items():
                click.echo(f"{path:55s} v{version}")
        await db.dispose_engine()

    asyncio.run(run())


@main.group()
def search() -> None:
    pass


@search.command("reindex")
def search_reindex() -> None:
    async def run() -> None:
        from vendii.core import db
        from vendii.modules.search.indexer import reindex_all

        db.init_engine(get_settings())
        async with db.transaction() as conn:
            click.echo(f"indexed {await reindex_all(conn)} listings")
        await db.dispose_engine()

    asyncio.run(run())


@main.command()
@click.option("--only", default="", help="comma list: relay,periodic,search-indexer,notifier,...")
def worker(only: str) -> None:
    from vendii.workers.runner import main as run

    asyncio.run(run([x for x in only.split(",") if x] or None))


@main.group()
def staff() -> None:
    pass


@staff.command("grant")
@click.argument("email")
@click.argument("role")
def staff_grant(email: str, role: str) -> None:
    async def run() -> None:
        from vendii.core import db

        db.init_engine(get_settings())
        async with db.transaction() as conn:
            n = await db.execute(conn, "INSERT INTO admin.staff_members (user_id, role_key) "
                                       "SELECT id, :r FROM identity.users WHERE email = :e ON CONFLICT DO NOTHING",
                                 {"r": role, "e": email})
        click.echo("granted" if n else "no change (unknown email, or already granted)")
        await db.dispose_engine()

    asyncio.run(run())


@main.group()
def media() -> None:
    pass


@media.command("secure-originals")
@click.option("--apply", is_flag=True, help="move the files; without it nothing changes and only the counts are shown")
def media_secure_originals(apply: bool) -> None:
    async def run() -> None:
        from vendii.core import db
        from vendii.modules.media.maintenance import secure_originals

        settings = get_settings()
        db.init_engine(settings)
        rep = await secure_originals(settings, apply=apply)
        verb = "moved" if apply else "to move"
        click.echo(f"originals {verb}: {rep.originals}; chat files made private: {rep.chat_files}; "
                   f"chat copies {verb}: {rep.chat_copies}")
        if rep.missing:
            click.echo(f"{len(rep.missing)} originals were not in storage (pointed at the private path anyway)")
        if not apply:
            click.echo("dry run — run again with --apply to move them")
        await db.dispose_engine()

    asyncio.run(run())


@main.group()
def dev() -> None:
    pass


@dev.command("seed")
def dev_seed() -> None:
    """Demo data: run after `migrate` and `catalog publish`."""
    from vendii.devseed import seed

    asyncio.run(seed())


if __name__ == "__main__":
    main()


@main.command("vapid-keys")
def vapid_keys() -> None:
    """Print a new VAPID key pair for browser push (set VENDII_VAPID_PUBLIC_KEY / VENDII_VAPID_PRIVATE_KEY)."""
    import base64

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    priv = key.private_numbers().private_value.to_bytes(32, "big")
    pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)

    def b64(b: bytes) -> str:
        return base64.urlsafe_b64encode(b).decode().rstrip("=")

    click.echo(f"VENDII_VAPID_PUBLIC_KEY={b64(pub)}")
    click.echo(f"VENDII_VAPID_PRIVATE_KEY={b64(priv)}")


@main.group()
def emails() -> None:
    """The email templates."""


@emails.command("preview")
@click.option("--out", "out_dir", default="email-previews", show_default=True, help="Folder to write the HTML into.")
@click.option("--logo", "logo_url", default=None, help="Use this logo address instead of the site's (e.g. file:///…).")
def emails_preview(out_dir: str, logo_url: str | None) -> None:
    """Write every email, in every language, with sample data (nothing is sent). Open index.html in a browser."""
    from pathlib import Path

    from vendii.modules.notify.previews import write

    n = write(Path(out_dir), logo_url=logo_url)
    click.echo(f"{n} emails written to {Path(out_dir).resolve()}/index.html")
