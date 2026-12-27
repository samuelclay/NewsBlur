"""apps/timeless/management/commands/timeless_pipeline.py: Resumable CLI for Timeless Reads.

Subcommands:
  sync_flaneur    Pull URLs + metadata from flaneur.sdan.io/api/public/v1/links
  sync_newsblur   Pull high-save evergreen stories from NewsBlur's archive
  crawl_links     Discover 1-hop outbound essay links from top fetched essays
  fetch_content   Fetch clean readable HTML directly from original publisher URLs
  backfill_dates  Resolve real publication dates for stories stuck on fetch dates
  tag             Classify essays with Claude Haiku (Anthropic Batch API or direct)
  poll_batches    Apply completed Anthropic Message Batch jobs to MongoDB
  embed           Generate OpenAI text-embedding-3-small 256-d + 64-d taste_z vectors
  index           Push active MTimelessStory docs into Elasticsearch
  backfill_read_users Populate TL:read_users:v1 from pre-existing TLRS:<user_id> Redis keys
  fit_value_model Refit global ridge V(x) value model from dwell telemetry
  seed_dev        Fetch + tag/fallback-seed a rich dev corpus across all 8 themes
"""

import datetime

from django.core.management.base import BaseCommand

from apps.timeless.dates import backfill_timeless_dates
from apps.timeless.enrich import embed_stories, poll_haiku_batches, submit_haiku_batch, tag_stories_direct
from apps.timeless.ingest import (
    crawl_outbound_links,
    fetch_pending_stories,
    hydrate_feeds_for_timeless_stories,
    resanitize_legacy_stories,
    sync_flaneur_index,
    sync_newsblur_evergreen,
)
from apps.timeless.models import MTimelessStory, MTimelessValueModel, backfill_timeless_read_users
from apps.timeless.ranker import FLOW_VERSION, fit_ridge_value_model, project_embedding_to_z
from apps.timeless.search import SearchTimelessStory


class Command(BaseCommand):
    help = "Run Timeless Reads corpus ingestion, Claude Haiku tagging, embeddings, and indexing."

    def add_arguments(self, parser):
        parser.add_argument(
            "stage",
            choices=[
                "sync_flaneur",
                "sync_newsblur",
                "crawl_links",
                "fetch_content",
                "resanitize",
                "hydrate_feeds",
                "backfill_dates",
                "tag",
                "poll_batches",
                "embed",
                "index",
                "backfill_read_users",
                "fit_value_model",
                "seed_dev",
            ],
        )
        parser.add_argument("--limit", type=int, default=500)
        parser.add_argument("--min-words", type=int, default=350)
        parser.add_argument("--min-saves", type=int, default=0)
        parser.add_argument("--feed-limit", type=int, default=200)
        parser.add_argument("--max-stories-per-month", type=int, default=45)
        parser.add_argument("--per-feed-cap", type=int, default=400)
        parser.add_argument("--per-feed-top", type=int, default=15)
        parser.add_argument("--skip-trending", action="store_true")
        parser.add_argument("--seed-limit", type=int, default=500)
        parser.add_argument("--min-inbound", type=int, default=2)
        parser.add_argument("--batch-size", type=int, default=2000)
        parser.add_argument("--retag", action="store_true")
        parser.add_argument("--reset-cursor", action="store_true")
        parser.add_argument("--mode", choices=["batch", "direct"], default="batch")
        parser.add_argument("--workers", type=int, default=10)
        parser.add_argument("--force", action="store_true")
        parser.add_argument("--reindex", action="store_true")
        parser.add_argument("--since", type=str, default="2026-12-20")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--no-haiku", action="store_true")
        parser.add_argument("--no-wayback", action="store_true")

    def handle(self, *args, **options):
        stage = options["stage"]
        limit = options["limit"]

        if stage == "sync_flaneur":
            res = sync_flaneur_index(
                limit=limit,
                min_words=options["min_words"],
                min_saves=options["min_saves"],
                reset_cursor=options["reset_cursor"],
            )
            self.stdout.write(f"sync_flaneur: {res}")

        elif stage == "sync_newsblur":
            res = sync_newsblur_evergreen(
                limit=limit,
                min_saves=max(options["min_saves"], 2),
                min_words=options["min_words"],
                feed_limit=options["feed_limit"],
                max_stories_per_month=options["max_stories_per_month"] or None,
                per_feed_cap=options["per_feed_cap"],
                per_feed_top=options["per_feed_top"],
                skip_trending=options["skip_trending"],
            )
            self.stdout.write(f"sync_newsblur: {res}")

        elif stage == "crawl_links":
            res = crawl_outbound_links(
                limit=limit,
                min_inbound=options["min_inbound"],
                seed_limit=options["seed_limit"],
            )
            self.stdout.write(f"crawl_links: {res}")

        elif stage == "fetch_content":
            res = fetch_pending_stories(limit=limit, workers=options["workers"])
            self.stdout.write(f"fetch_content: {res}")

        elif stage == "resanitize":
            res = resanitize_legacy_stories(limit=limit)
            self.stdout.write(f"resanitize: {res}")

        elif stage == "hydrate_feeds":
            res = hydrate_feeds_for_timeless_stories(
                limit=limit,
                workers=options["workers"],
                force=options["force"],
            )
            self.stdout.write(f"hydrate_feeds: {res}")

        elif stage == "backfill_dates":
            since_dt = datetime.datetime.strptime(options["since"], "%Y-%m-%d")
            res = backfill_timeless_dates(
                since=since_dt,
                limit=limit,
                workers=options["workers"],
                use_haiku=not options["no_haiku"],
                use_wayback=not options["no_wayback"],
                dry_run=options["dry_run"],
            )
            self.stdout.write(f"backfill_dates: {res}")

        elif stage == "tag":
            if options["retag"]:
                cleared = MTimelessStory.objects(fetch_status="fetched", tagged_at__ne=None).update(
                    unset__tagged_at=1,
                    unset__tagging_batch_id=1,
                    unset__tagging_claimed_at=1,
                )
                self.stdout.write(f"retag: cleared tagged_at on {cleared} fetched stories")
            if options["mode"] == "direct":
                res = tag_stories_direct(limit=limit, workers=options["workers"])
                self.stdout.write(f"tag (direct): {res}")
            else:
                batch_size = max(1, min(options["batch_size"], 5000))
                remaining = limit
                batch_ids = []
                while remaining > 0:
                    chunk = min(batch_size, remaining)
                    job = submit_haiku_batch(limit=chunk)
                    if not job:
                        break
                    batch_ids.append(f"{job.batch_id}({len(job.story_hashes or [])})")
                    remaining -= len(job.story_hashes or [])
                    if len(job.story_hashes or []) < chunk:
                        break
                self.stdout.write(
                    f"tag (batch): {', '.join(batch_ids) if batch_ids else 'no untagged stories'}"
                )

        elif stage == "poll_batches":
            res = poll_haiku_batches()
            self.stdout.write(f"poll_batches: {res}")

        elif stage == "embed":
            res = embed_stories(limit=limit)
            self.stdout.write(f"embed: {res}")

        elif stage == "index":
            if options["reindex"]:
                SearchTimelessStory.create_elasticsearch_mapping(delete=True)
                # Clear indexed_at across all essays so bounded --limit runs and SyncTimelessCorpus
                # can resume indexing the rest of the corpus without deleting the index again.
                MTimelessStory.objects(indexed_at__ne=None).update(unset__indexed_at=1)
            else:
                SearchTimelessStory.create_elasticsearch_mapping(delete=False)
            qs = MTimelessStory.objects(is_active=True, indexed_at=None)
            count = 0
            now = datetime.datetime.utcnow()
            for story in qs.limit(limit):
                if SearchTimelessStory.index_story(story):
                    story.indexed_at = now
                    story.save()
                    count += 1
            self.stdout.write(f"index: indexed {count} stories")

        elif stage == "backfill_read_users":
            added = backfill_timeless_read_users(batch_size=options["batch_size"])
            self.stdout.write(f"backfill_read_users: indexed {added} users into TL:read_users:v1")

        elif stage == "fit_value_model":
            stories = [
                s.to_ranker_dict() for s in MTimelessStory.objects(is_active=True, dwell_n__gt=0).limit(50000)
            ]
            fitted = fit_ridge_value_model(stories)
            if not fitted:
                self.stdout.write("fit_value_model: not enough dwell observations yet (< 10)")
                return
            MTimelessValueModel.objects(version=FLOW_VERSION).update_one(
                set__n=fitted["n"],
                set__w=fitted["w"],
                set__se=fitted["se"],
                set__updated_at=datetime.datetime.utcnow(),
                upsert=True,
            )
            self.stdout.write(f"fit_value_model: fitted V(x) on {fitted['n']} stories")

        elif stage == "seed_dev":
            self._seed_dev_corpus(limit=min(limit, 80))

    def _seed_dev_corpus(self, limit=40):
        """Bootstrap a live dev sample from flaneur + real publisher fetches (with deterministic fallback)."""
        import numpy as np

        self.stdout.write("Seeding dev Timeless Reads corpus from Flaneur public index...")
        try:
            sync_res = sync_flaneur_index(limit=limit, min_words=500, min_saves=10, reset_cursor=True)
            self.stdout.write(f"  synced: {sync_res}")
            fetch_res = fetch_pending_stories(limit=limit, timeout=12)
            self.stdout.write(f"  fetched: {fetch_res}")
        except Exception as e:
            self.stdout.write(f"  live fetch skipped ({e}); continuing with local essays")

        # Try direct Haiku tagging + OpenAI embeddings if keys exist, else fill deterministic dev defaults
        fetched = list(MTimelessStory.objects(fetch_status="fetched").limit(limit))
        if fetched:
            try:
                tag_res = tag_stories_direct(limit=min(len(fetched), 25))
                self.stdout.write(f"  haiku tagged: {tag_res}")
            except Exception as e:
                self.stdout.write(f"  haiku tagging skipped ({e}); assigning fallback metadata")
            try:
                emb_res = embed_stories(limit=len(fetched))
                self.stdout.write(f"  embedded: {emb_res}")
            except Exception as e:
                self.stdout.write(f"  embeddings skipped ({e}); assigning deterministic dev vectors")

        # Ensure every fetched essay has a hook, style_tags, and 64-d taste_z so dev UI works offline too
        for idx, story in enumerate(MTimelessStory.objects(fetch_status="fetched")):
            changed = False
            if not story.style_tags:
                if story.reading_minutes >= 12:
                    story.style_tags = ["Deep Dive"]
                elif story.reading_minutes <= 5:
                    story.style_tags = ["Personal Essay"]
                else:
                    story.style_tags = ["Firsthand"]
                changed = True
            if not story.hook:
                plain = story.story_content
                import re

                text = re.sub(r"<[^>]+>", " ", plain or "")
                text = " ".join(text.split())
                story.hook = (text[:145].rsplit(" ", 1)[0] + "…") if len(text) > 145 else text
                changed = True
            if not story.taste_z:
                rng = np.random.RandomState(1000 + story.region_id * 100 + idx)
                base = np.zeros(256, dtype=np.float32)
                slot = int(story.region_id or 0) % 25
                base[slot * 10 : (slot + 1) * 10] = 1.0
                vec = base + rng.normal(0.0, 0.25, 256).astype(np.float32)
                vec = vec / (np.linalg.norm(vec) + 1e-8)
                story.content_vector = [round(float(v), 6) for v in vec.tolist()]
                story.taste_z = project_embedding_to_z(vec)
                changed = True
            if changed:
                story.sync_derived_fields()
                story.save()

        # Index into Elasticsearch
        SearchTimelessStory.create_elasticsearch_mapping(delete=False)
        indexed = 0
        for story in MTimelessStory.objects(is_active=True):
            if SearchTimelessStory.index_story(story):
                story.indexed_at = datetime.datetime.utcnow()
                story.save()
                indexed += 1
        self.stdout.write(
            f"seed_dev complete: {MTimelessStory.objects(is_active=True).count()} active stories, {indexed} indexed"
        )
