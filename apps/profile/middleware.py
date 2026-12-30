import datetime
import random
import re
import time

import redis
from django.conf import settings
from django.db import connection
from django.http import HttpResponse
from django.template import Context, Template
from sentry_sdk import capture_exception

from apps.statistics.rstats import round_time
from utils import json_functions as json
from utils import log as logging
from utils.request_introspection_middleware import loggable_post

# middleware.py: SCIM requests (apps/team/scim.py), matched by this path prefix alone. A team's identity provider
# syncs many teams' directories from shared addresses, whatever client it uses, and the query of a SCIM request
# holds a person's work email, so these requests are left out of the per address count, the User-Agent check and
# the ban check, and nothing of them is logged here. apps/team/scim.py limits them itself: each token's requests, and
# each address's tokens that no team holds.
SCIM_PATH_PREFIX = "/scim/v2/"


class LastSeenMiddleware(object):
    def __init__(self, get_response=None):
        self.get_response = get_response

    def process_response(self, request, response):
        if (
            (
                request.path == "/"
                or request.path.startswith("/reader/refresh_feeds")
                or request.path.startswith("/reader/load_feeds")
                or request.path.startswith("/reader/feeds")
            )
            and hasattr(request, "user")
            and request.user.is_authenticated
        ):
            hour_ago = datetime.datetime.utcnow() - datetime.timedelta(minutes=60)
            ip = request.META.get("HTTP_X_FORWARDED_FOR", None) or request.META["REMOTE_ADDR"]
            if request.user.profile.last_seen_on < hour_ago:
                logging.user(
                    request, "~FG~BBRepeat visitor: ~SB%s (%s)" % (request.user.profile.last_seen_on, ip)
                )
                from apps.profile.tasks import CleanupUser

                CleanupUser.delay(user_id=request.user.pk)
                if request.user.profile.is_pro:
                    # middleware.py: a teammate's visit counts as their team owner's (apps/team/tasks.py
                    # TeamOwnerSeen) and checks whether the absence crosses their "While you were out" threshold.
                    # Everyone on a team carries Premium Pro, so other accounts queue nothing.
                    from apps.team.tasks import TeamOwnerSeen

                    away_seconds = int(
                        (datetime.datetime.utcnow() - request.user.profile.last_seen_on).total_seconds()
                    )
                    TeamOwnerSeen.delay(user_id=request.user.pk, away_seconds=away_seconds)
            elif settings.DEBUG:
                logging.user(
                    request,
                    "~FG~BBRepeat visitor (ignored): ~SB%s (%s)" % (request.user.profile.last_seen_on, ip),
                )

            request.user.profile.last_seen_on = datetime.datetime.utcnow()
            request.user.profile.last_seen_ip = ip[-15:]
            activity_fields = ["last_seen_on", "last_seen_ip"]
            # middleware.py records the same activity used by the existing monthly-active user metric.
            from utils.languages import normalize_language

            language = normalize_language(getattr(request, "LANGUAGE_CODE", None))
            has_language_context = (
                getattr(request, "language_preference", "auto") != "auto"
                or request.META.get("HTTP_ACCEPT_LANGUAGE", "").strip()
            )
            if language and language != "auto" and has_language_context:
                request.user.profile.last_read_language = language
                activity_fields.append("last_read_language")
            # A concurrent receipt in apps/profile/views.py can change the tier during a feed request.
            # middleware.py: and a team seat can change it too, so an open reader tab's polls write only these
            # columns and never write back a profile a payment or a seat changed while the request ran.
            request.user.profile.save(update_fields=activity_fields)

        return response

    def __call__(self, request):
        response = None
        if hasattr(self, "process_request"):
            response = self.process_request(request)
        if not response:
            response = self.get_response(request)
        if hasattr(self, "process_response"):
            response = self.process_response(request, response)

        return response


class DBProfilerMiddleware:
    def __init__(self, get_response=None):
        self.get_response = get_response

    def process_request(self, request):
        setattr(request, "activated_segments", [])
        if (
            # request.path.startswith('/reader/feed') or
            request.path.startswith("/reader/feed/")
            # A sampled request leaves ORIGINAL_DEBUG on the global settings, which would leak into
            # every later test, so the test settings (TEST_DEBUG) never sample.
            and not getattr(settings, "TEST_DEBUG", False)
        ) and random.random() < 0.05:
            request.activated_segments.append("db_profiler")
            connection.use_debug_cursor = True
            setattr(settings, "ORIGINAL_DEBUG", settings.DEBUG)
            settings.DEBUG = True

    def process_celery(self):
        setattr(self, "activated_segments", [])
        if random.random() < 0.01 or settings.DEBUG_QUERIES:
            self.activated_segments.append("db_profiler")
            connection.use_debug_cursor = True
            setattr(settings, "ORIGINAL_DEBUG", settings.DEBUG)
            settings.DEBUG = True
            return self

    def process_exception(self, request, exception):
        if hasattr(request, "sql_times_elapsed"):
            self._save_times(request.sql_times_elapsed)

    def process_response(self, request, response):
        if hasattr(request, "sql_times_elapsed"):
            # middleware = SQLLogToConsoleMiddleware()
            # middleware.process_celery(self)
            # logging.debug(" ---> ~FGProfiling~FB app: %s" % request.sql_times_elapsed)
            self._save_times(request.sql_times_elapsed)
        return response

    def process_celery_finished(self):
        middleware = SQLLogToConsoleMiddleware()
        middleware.process_celery(self)
        if hasattr(self, "sql_times_elapsed"):
            logging.debug(" ---> ~FGProfiling~FB task: %s" % self.sql_times_elapsed)
            self._save_times(self.sql_times_elapsed, "task_")

    def process_request_finished(self):
        middleware = SQLLogToConsoleMiddleware()
        middleware.process_celery(self)
        if hasattr(self, "sql_times_elapsed"):
            logging.debug(" ---> ~FGProfiling~FB app: %s" % self.sql_times_elapsed)
            self._save_times(self.sql_times_elapsed, "app_")

    def _save_times(self, db_times, prefix=""):
        if not db_times:
            return

        r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        pipe = r.pipeline()
        minute = round_time(round_to=60)
        for db, duration in list(db_times.items()):
            key = "DB:%s%s:%s" % (prefix, db, minute.strftime("%s"))
            pipe.incr("%s:c" % key)
            pipe.expireat("%s:c" % key, (minute + datetime.timedelta(days=2)).strftime("%s"))
            if duration:
                pipe.incrbyfloat("%s:t" % key, duration)
                pipe.expireat("%s:t" % key, (minute + datetime.timedelta(days=2)).strftime("%s"))
        pipe.execute()

    def __call__(self, request):
        response = None
        if hasattr(self, "process_request"):
            response = self.process_request(request)
        if not response:
            response = self.get_response(request)
        if hasattr(self, "process_response"):
            response = self.process_response(request, response)

        return response


class SQLLogToConsoleMiddleware:
    def __init__(self, get_response=None):
        self.get_response = get_response

    def activated(self, request):
        # middleware.py: a SCIM request's SQL holds the work email of its query (SCIM_PATH_PREFIX).
        if getattr(request, "path", "").startswith(SCIM_PATH_PREFIX):
            return False
        return settings.DEBUG_QUERIES or (
            hasattr(request, "activated_segments") and "db_profiler" in request.activated_segments
        )

    def process_request(self, request):
        # Turns on recording of this request's Mongo and Redis commands onto connection.queriesx
        # (utils/mongo_command_monitor.py recording_queries); process_response reads them and turns
        # recording off again, so unprofiled requests don't keep a list that only grows.
        if self.activated(request):
            connection.queriesx = []

    def process_response(self, request, response):
        if not self.activated(request):
            return response
        # Take what was recorded and turn recording off whatever happens below, so a profiled request
        # or task that ran no SQL doesn't leave it on for every later one on this thread.
        recorded = getattr(connection, "queriesx", None) or []
        connection.queriesx = None
        if connection.queries:
            queries = connection.queries
            queries.extend(recorded)
            time_elapsed = sum([float(q["time"]) for q in connection.queries])
            for query in queries:
                sql_time = float(query["time"])
                query["color"] = "~FC" if sql_time < 0.015 else "~FK~SB" if sql_time < 0.05 else "~FR~SB"
                if query.get("mongo"):
                    query["sql"] = "~FM%s %s: %s" % (
                        query["mongo"]["op"],
                        query["mongo"]["collection"],
                        query["mongo"]["query"],
                    )
                elif query.get("redis_user"):
                    query["sql"] = "~FC%s" % (query["redis_user"]["query"])
                elif query.get("redis_story"):
                    query["sql"] = "~FC%s" % (query["redis_story"]["query"])
                elif query.get("redis_session"):
                    query["sql"] = "~FC%s" % (query["redis_session"]["query"])
                elif query.get("redis_pubsub"):
                    query["sql"] = "~FC%s" % (query["redis_pubsub"]["query"])
                elif query.get("db_redis"):
                    query["sql"] = "~FC%s" % (query["db_redis"]["query"])
                elif "sql" not in query:
                    logging.debug(" ***> Query log missing: %s" % query)
                else:
                    query["sql"] = re.sub(r"SELECT (.*?) FROM", "SELECT * FROM", query["sql"])
                    query["sql"] = re.sub(r"SELECT", "~FYSELECT", query["sql"])
                    query["sql"] = re.sub(r"INSERT", "~FGINSERT", query["sql"])
                    query["sql"] = re.sub(r"UPDATE", "~FY~SBUPDATE", query["sql"])
                    query["sql"] = re.sub(r"DELETE", "~FR~SBDELETE", query["sql"])

            if settings.DEBUG_QUERIES and not getattr(settings, "DEBUG_QUERIES_SUMMARY_ONLY", False):
                t = Template(
                    "{% for sql in sqllog %}{% if not forloop.first %}                  {% endif %}[{{forloop.counter}}] {{sql.color}}{{sql.time}}~SN~FW: {{sql.sql|safe}}{% if not forloop.last %}\n{% endif %}{% endfor %}"
                )
                logging.debug(
                    t.render(
                        Context(
                            {
                                "sqllog": queries,
                                "count": len(queries),
                                "time": time_elapsed,
                            }
                        )
                    )
                )
            sql_queries = [
                q
                for q in queries
                if not q.get("mongo")
                and not q.get("redis_user")
                and not q.get("redis_story")
                and not q.get("redis_session")
                and not q.get("redis_pubsub")
            ]
            mongo_queries = [q for q in queries if q.get("mongo")]
            redis_user_queries = [q for q in queries if q.get("redis_user")]
            redis_story_queries = [q for q in queries if q.get("redis_story")]
            redis_session_queries = [q for q in queries if q.get("redis_session")]
            redis_pubsub_queries = [q for q in queries if q.get("redis_pubsub")]
            times_elapsed = {
                "sql": sum(float(q["time"]) for q in sql_queries),
                "mongo": sum(float(q["time"]) for q in mongo_queries),
                "redis_user": sum(float(q["time"]) for q in redis_user_queries),
                "redis_story": sum(float(q["time"]) for q in redis_story_queries),
                "redis_session": sum(float(q["time"]) for q in redis_session_queries),
                "redis_pubsub": sum(float(q["time"]) for q in redis_pubsub_queries),
            }
            call_counts = {
                "sql": len(sql_queries),
                "mongo": len(mongo_queries),
                "redis_user": len(redis_user_queries),
                "redis_story": len(redis_story_queries),
                "redis_session": len(redis_session_queries),
                "redis_pubsub": len(redis_pubsub_queries),
            }
            setattr(request, "sql_times_elapsed", times_elapsed)
            setattr(request, "sql_call_counts", call_counts)
        else:
            print(" ***> No queries")
        if not getattr(settings, "ORIGINAL_DEBUG", settings.DEBUG):
            settings.DEBUG = False

        return response

    def process_celery(self, profiler):
        self.process_response(profiler, None)
        if not getattr(settings, "ORIGINAL_DEBUG", settings.DEBUG):
            settings.DEBUG = False

    def __call__(self, request):
        response = None
        if hasattr(self, "process_request"):
            response = self.process_request(request)
        if not response:
            response = self.get_response(request)
        if hasattr(self, "process_response"):
            response = self.process_response(request, response)

        return response


SIMPSONS_QUOTES = [
    ("Homer", "D'oh."),
    ("Ralph", "Me fail English? That's unpossible."),
    (
        "Lionel Hutz",
        'This is the greatest case of false advertising I\'ve seen since I sued the movie "The Never Ending Story."',
    ),
    ("Sideshow Bob", "No children have ever meddled with the Republican Party and lived to tell about it."),
    (
        "Troy McClure",
        "Don't kid yourself, Jimmy. If a cow ever got the chance, he'd eat you and everyone you care about!",
    ),
    ("Comic Book Guy", "The Internet King? I wonder if he could provide faster nudity..."),
    ("Homer", "Oh, so they have Internet on computers now!"),
    (
        "Ned Flanders",
        "I've done everything the Bible says - even the stuff that contradicts the other stuff!",
    ),
    (
        "Comic Book Guy",
        'Your questions have become more redundant and annoying than the last three "Highlander" movies.',
    ),
    ("Chief Wiggum", "Uh, no, you got the wrong number. This is 9-1...2."),
    (
        "Sideshow Bob",
        "I'll be back. You can't keep the Democrats out of the White House forever, and when they get in, I'm back on the streets, with all my criminal buddies.",
    ),
    (
        "Homer",
        "When I held that gun in my hand, I felt a surge of power...like God must feel when he's holding a gun.",
    ),
    (
        "Nelson",
        "Dad didn't leave... When he comes back from the store, he's going to wave those pop-tarts right in your face!",
    ),
    (
        "Milhouse",
        "Remember the time he ate my goldfish? And you lied and said I never had goldfish. Then why did I have the bowl, Bart? *Why did I have the bowl?*",
    ),
    (
        "Lionel Hutz",
        'Well, he\'s kind of had it in for me ever since I accidentally ran over his dog. Actually, replace "accidentally" with "repeatedly" and replace "dog" with "son."',
    ),
    (
        "Comic Book Guy",
        'Last night\'s "Itchy and Scratchy Show" was, without a doubt, the worst episode *ever.* Rest assured, I was on the Internet within minutes, registering my disgust throughout the world.',
    ),
    ("Homer", "I'm normally not a praying man, but if you're up there, please save me, Superman."),
    ("Homer", "Save me, Jeebus."),
    ("Mayor Quimby", "I stand by my racial slur."),
    ("Comic Book Guy", "Oh, loneliness and cheeseburgers are a dangerous mix."),
    (
        "Homer",
        "You don't like your job, you don't strike. You go in every day and do it really half-assed. That's the American way.",
    ),
    (
        "Chief Wiggum",
        "Fat Tony is a cancer on this fair city! He is the cancer and I am the...uh...what cures cancer?",
    ),
    (
        "Homer",
        "Bart, with $10,000 we'd be millionaires! We could buy all kinds of useful things like...love!",
    ),
    ("Homer", "Fame was like a drug. But what was even more like a drug were the drugs."),
    (
        "Homer",
        'Books are useless! I only ever read one book, "To Kill A Mockingbird," and it gave me absolutely no insight on how to kill mockingbirds! Sure it taught me not to judge a man by the color of his skin...but what good does *that* do me?',
    ),
    (
        "Chief Wiggum",
        "Can't you people take the law into your own hands? I mean, we can't be policing the entire city!",
    ),
    (
        "Homer",
        "Weaseling out of things is important to learn. It's what separates us from the animals...except the weasel.",
    ),
    (
        "Reverend Lovejoy",
        "Marge, just about everything's a sin. [holds up a Bible] Y'ever sat down and read this thing? Technically we're not supposed to go to the bathroom.",
    ),
    (
        "Homer",
        "You know, the one with all the well meaning rules that don't work out in real life, uh, Christianity.",
    ),
    ("Smithers", 'Uh, no, they\'re saying "Boo-urns, Boo-urns."'),
    ("Hans Moleman", 'I was saying "Boo-urns."'),
    ("Homer", "Kids, you tried your best and you failed miserably. The lesson is, never try."),
    ("Homer", "Here's to alcohol, the cause of - and solution to - all life's problems."),
    (
        "Homer",
        "When will I learn? The answers to life's problems aren't at the bottom of a bottle, they're on TV!",
    ),
    ("Chief Wiggum", "I hope this has taught you kids a lesson: kids never learn."),
    (
        "Homer",
        "How is education supposed to make me feel smarter? Besides, every time I learn something new, it pushes some old stuff out of my brain. Remember when I took that home winemaking course, and I forgot how to drive?",
    ),
    ("Homer", "Homer no function beer well without."),
    ("Duffman", "Duffman can't breathe! OH NO!"),
    (
        "Grandpa Simpson",
        "Dear Mr. President, There are too many states nowadays. Please, eliminate three. P.S. I am not a crackpot.",
    ),
    (
        "Homer",
        "Old people don't need companionship. They need to be isolated and studied so it can be determined what nutrients they have that might be extracted for our personal use.",
    ),
    (
        "Troy McClure",
        'Hi. I\'m Troy McClure. You may remember me from such self-help tapes as "Smoke Yourself Thin" and "Get Some Confidence, Stupid!"',
    ),
    ("Homer", "A woman is a lot like a refrigerator. Six feet tall, 300 pounds...it makes ice."),
    (
        "Homer",
        "Son, a woman is like a beer. They smell good, they look good, you'd step over your own mother just to get one! But you can't stop at one. You wanna drink another woman!",
    ),
    ("Homer", "Facts are meaningless. You could use facts to prove anything that's even remotely true!"),
    (
        "Mr Burns",
        "I'll keep it short and sweet - Family. Religion. Friendship. These are the three demons you must slay if you wish to succeed in business.",
    ),
    (
        "Kent Brockman",
        "...And the fluffy kitten played with that ball of string all through the night. On a lighter note, a Kwik-E-Mart clerk was brutally murdered last night.",
    ),
    (
        "Ralph",
        "Mrs. Krabappel and Principal Skinner were in the closet making babies and I saw one of the babies and then the baby looked at me.",
    ),
    ("Apu", "Please do not offer my god a peanut."),
    ("Homer", "You don't win friends with salad."),
    ("Mr Burns", "I don't like being outdoors, Smithers. For one thing, there's too many fat children."),
    (
        "Sideshow Bob",
        "Attempted murder? Now honestly, what is that? Do they give a Nobel Prize for attempted chemistry?",
    ),
    ("Chief Wiggum", "They only come out in the night. Or in this case, the day."),
    ("Mr Burns", "Whoa, slow down there, maestro. There's a *New* Mexico?"),
    ("Homer", "He didn't give you gay, did he? Did he?!"),
    (
        "Comic Book Guy",
        "But, Aquaman, you cannot marry a woman without gills. You're from two different worlds... Oh, I've wasted my life.",
    ),
    ("Homer", "Marge, it takes two to lie. One to lie and one to listen."),
    (
        "Superintendent Chalmers",
        "I've had it with this school, Skinner. Low test scores, class after class of ugly, ugly children...",
    ),
    ("Mr Burns", "What good is money if it can't inspire terror in your fellow man?"),
    ("Homer", "Oh, everything looks bad if you remember it."),
    ("Ralph", "Slow down, Bart! My legs don't know how to be as long as yours."),
    ("Homer", "Donuts. Is there anything they can't do?"),
    (
        "Frink",
        "Brace yourselves gentlemen. According to the gas chromatograph, the secret ingredient is... Love!? Who's been screwing with this thing?",
    ),
    (
        "Apu",
        "Yes! I am a citizen! Now which way to the welfare office? I'm kidding, I'm kidding. I work, I work.",
    ),
    ("Milhouse", "We started out like Romeo and Juliet, but it ended up in tragedy."),
    (
        "Mr Burns",
        "A lifetime of working with nuclear power has left me with a healthy green glow...and left me as impotent as a Nevada boxing commissioner.",
    ),
    ("Homer", "Kids, kids. I'm not going to die. That only happens to bad people."),
    ("Milhouse", "Look out, Itchy! He's Irish!"),
    (
        "Homer",
        "I'm going to the back seat of my car, with the woman I love, and I won't be back for ten minutes!",
    ),
    ("Smithers", "I'm allergic to bee stings. They cause me to, uh, die."),
    ("Barney", "Aaah! Natural light! Get it off me! Get it off me!"),
    (
        "Principal Skinner",
        "That's why I love elementary school, Edna. The children believe anything you tell them.",
    ),
    (
        "Sideshow Bob",
        "Your guilty consciences may make you vote Democratic, but secretly you all yearn for a Republican president to lower taxes, brutalize criminals, and rule you like a king!",
    ),
    ("Barney", "Jesus must be spinning in his grave!"),
    (
        "Superintendent Chalmers",
        '"Thank the Lord"? That sounded like a prayer. A prayer in a public school. God has no place within these walls, just like facts don\'t have a place within an organized religion.',
    ),
    ("Mr Burns", "[answering the phone] Ahoy hoy?"),
    ("Comic Book Guy", "Oh, a *sarcasm* detector. Oh, that's a *really* useful invention!"),
    ("Marge", "Our differences are only skin deep, but our sames go down to the bone."),
    ("Homer", "What's the point of going out? We're just going to wind up back here anyway."),
    ("Marge", "Get ready, skanks! It's time for the truth train!"),
    ("Bill Gates", "I didn't get rich by signing checks."),
    (
        "Principal Skinner",
        "Fire can be our friend; whether it's toasting marshmallows or raining down on Charlie.",
    ),
    (
        "Homer",
        "Oh, I'm in no condition to drive. Wait a minute. I don't have to listen to myself. I'm drunk.",
    ),
    ("Homer", "And here I am using my own lungs like a sucker."),
    ("Comic Book Guy", "Human contact: the final frontier."),
    ("Homer", "I hope I didn't brain my damage."),
    (
        "Krusty the Clown",
        "And now, in the spirit of the season: start shopping. And for every dollar of Krusty merchandise you buy, I will be nice to a sick kid. For legal purposes, sick kids may include hookers with a cold.",
    ),
    ("Homer", "I'm a Spalding Gray in a Rick Dees world."),
    ("Dr Nick", "Inflammable means flammable? What a country."),
    ("Homer", "Beer. Now there's a temporary solution."),
    ("Comic Book Guy", "Stan Lee never left. I'm afraid his mind is no longer in mint condition."),
    ("Nelson", "Shoplifting is a victimless crime. Like punching someone in the dark."),
    (
        "Krusty the Clown",
        "Kids, we need to talk for a moment about Krusty Brand Chew Goo Gum Like Substance. We all knew it contained spider eggs, but the hantavirus? That came out of left field. So if you're experiencing numbness and/or comas, send five dollars to antidote, PO box...",
    ),
    ("Milhouse", "I can't go to juvie. They use guys like me as currency."),
    (
        "Homer",
        "Son, when you participate in sporting events, it's not whether you win or lose: it's how drunk you get.",
    ),
    ("Homer", "I like my beer cold, my TV loud and my homosexuals flaming."),
    ("Apu", "Thank you, steal again."),
    (
        "Homer",
        "Marge, you being a cop makes you the man! Which makes me the woman - and I have no interest in that, besides occasionally wearing the underwear, which as we discussed, is strictly a comfort thing.",
    ),
    (
        "Ed Begley Jr",
        "I prefer a vehicle that doesn't hurt Mother Earth. It's a go-cart, powered by my own sense of self-satisfaction.",
    ),
    ("Bart", "I didn't think it was physically possible, but this both sucks *and* blows."),
    (
        "Homer",
        "How could you?! Haven't you learned anything from that guy who gives those sermons at church? Captain Whatshisname? We live in a society of laws! Why do you think I took you to all those Police Academy movies? For fun? Well, I didn't hear anybody laughing, did you? Except at that guy who made sound effects. Makes sound effects and laughs. Where was I? Oh yeah! Stay out of my booze.",
    ),
    ("Homer", "Lisa, vampires are make-believe, like elves, gremlins, and Eskimos."),
]


class SimpsonsMiddleware:
    def __init__(self, get_response=None):
        self.get_response = get_response

    def process_response(self, request, response):
        quote = random.choice(SIMPSONS_QUOTES)
        source = quote[0].replace(" ", "-")
        response["X-%s" % source] = quote[1]

        return response

    def __call__(self, request):
        response = None
        if hasattr(self, "process_request"):
            response = self.process_request(request)
        if not response:
            response = self.get_response(request)
        if hasattr(self, "process_response"):
            response = self.process_response(request, response)

        return response


class ServerHostnameMiddleware:
    def __init__(self, get_response=None):
        self.get_response = get_response

    def process_response(self, request, response):
        response["X-gunicorn-server"] = settings.SERVER_NAME

        return response

    def __call__(self, request):
        response = None
        if hasattr(self, "process_request"):
            response = self.process_request(request)
        if not response:
            response = self.get_response(request)
        if hasattr(self, "process_response"):
            response = self.process_response(request, response)

        return response


class ServerTimingMiddleware:
    """Adds Server-Timing header for full request lifecycle visibility.

    Must be first in MIDDLEWARE to capture total time including all middleware.
    Measures three phases:
      - haproxy_queue: HAProxy accept to Gunicorn worker pickup (requires X-Request-Start header)
      - middleware: Gunicorn worker pickup to TimingMiddleware (Session, Auth, etc.)
      - app: TimingMiddleware to response (view processing + DB queries)
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request._server_timing_start = time.time()
        response = self.get_response(request)

        now = time.time()
        total = now - request._server_timing_start
        metrics = []
        metrics.append("total;dur=%.1f" % (total * 1000))

        if hasattr(request, "start_time"):
            middleware_time = request.start_time - request._server_timing_start
            app_time = now - request.start_time
            metrics.append("middleware;dur=%.1f" % (middleware_time * 1000))
            metrics.append("app;dur=%.1f" % (app_time * 1000))

        haproxy_start = request.META.get("HTTP_X_REQUEST_START")
        if haproxy_start:
            try:
                # HAProxy sends %[date()]%[date_us()] = epoch_seconds + microseconds
                # e.g. "1711152000123456" where 1711152000 is epoch and 123456 is microseconds
                raw = haproxy_start.strip()
                if len(raw) > 10:
                    epoch_s = int(raw[:10])
                    us = int(raw[10:])
                    haproxy_ts = epoch_s + us / 1_000_000.0
                else:
                    haproxy_ts = float(raw)
                queue_time = request._server_timing_start - haproxy_ts
                if queue_time >= 0:
                    metrics.append("queue;dur=%.1f" % (queue_time * 1000))
            except (ValueError, TypeError):
                pass

        if hasattr(request, "sql_times_elapsed"):
            times = request.sql_times_elapsed
            for key in ["sql", "mongo"]:
                if key in times and times[key] > 0:
                    metrics.append("%s;dur=%.1f" % (key, times[key] * 1000))

        response["Server-Timing"] = ", ".join(metrics)
        return response


class TimingMiddleware:
    def __init__(self, get_response=None):
        self.get_response = get_response

    def process_request(self, request):
        setattr(request, "start_time", time.time())

    def __call__(self, request):
        response = self.process_request(request)
        if not response:
            response = self.get_response(request)

        return response


BANNED_USER_AGENTS = (
    "feed reader-background",
    "missing",
)

BANNED_USERNAMES = ()


class UserAgentBanMiddleware:
    def __init__(self, get_response=None):
        self.get_response = get_response

    def process_request(self, request):
        user_agent = request.environ.get("HTTP_USER_AGENT", "missing").lower()

        if "profile" in request.path:
            return
        if "haproxy" in request.path:
            return
        if "account" in request.path:
            return
        if "push" in request.path:
            return
        # Public OAuth discovery documents (apps/mcp/views.py). The Python MCP SDK
        # fetches them without a User-Agent, so banning "missing" here made
        # server-side MCP clients like Littlebird skip OAuth (forum #13806).
        if request.path.startswith("/.well-known/"):
            return
        # middleware.py: SCIM requests (SCIM_PATH_PREFIX).
        if request.path.startswith(SCIM_PATH_PREFIX):
            return
        if getattr(settings, "TEST_DEBUG"):
            return
        if any(ua in user_agent for ua in BANNED_USER_AGENTS):
            data = {"error": "User agent banned: %s" % user_agent, "code": -1}
            ip = request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "unknown"))
            host = request.META.get("HTTP_HOST", "unknown")
            full_path = request.get_full_path()  # Includes query string
            body = ""
            if request.method == "POST":
                try:
                    body = " body=%s" % dict(loggable_post(request))
                except Exception:
                    pass
            logging.user(
                request,
                "~FW~BR~SB BLOCKED ~BT~FR Banned UA: ~SB%s~SN~FR %s %s%s" % (ip, host, full_path, body),
            )

            return HttpResponse(json.encode(data), status=403, content_type="text/json")

        if (
            getattr(request, "user", None)
            and request.user.is_authenticated
            and any(username == request.user.username for username in BANNED_USERNAMES)
        ):
            data = {"error": "User banned: %s" % request.user.username, "code": -1}
            ip = request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", "unknown"))
            full_path = request.get_full_path()
            body = ""
            if request.method == "POST":
                try:
                    body = " body=%s" % dict(loggable_post(request))
                except Exception:
                    pass
            logging.user(
                request,
                "~FW~BR~SB BLOCKED ~BT~FR Banned User: ~SB%s~SN~FR %s %s%s"
                % (request.user.username, ip, full_path, body),
            )

            return HttpResponse(json.encode(data), status=403, content_type="text/json")

    def __call__(self, request):
        response = None
        if hasattr(self, "process_request"):
            response = self.process_request(request)
        if not response:
            response = self.get_response(request)
        if hasattr(self, "process_response"):
            response = self.process_response(request, response)

        return response


class AttackBanMiddleware:
    """
    Detect malicious payloads (JNDI/Log4Shell, XSS, SQLi, path traversal, null bytes)
    in query strings, POST bodies, and URL paths. Auto-bans offending IPs for 24 hours.
    Requesting a trap, a path only a scanner asks for, bans the IP for good.
    A banned IP can still load the sign-in pages, a limited number of times a minute.

    Banned IPs are checked first (fast Redis MGET) before payload inspection.
    Placed after AuthenticationMiddleware so request.user is available for logging.

    See utils/ip_rate_tracker.py AttackDetector for pattern details.
    """

    # Paths to skip: health checks, and endpoints that receive third-party
    # content by design (HTML in emails, RSS/Atom feed entries). Content on
    # these paths is sanitized downstream by the Scrubber, not here. SCIM
    # requests are left out too (SCIM_PATH_PREFIX).
    SKIP_PATHS = ("/haproxy", "/newsletters/", "/push/", SCIM_PATH_PREFIX)

    def __init__(self, get_response=None):
        self.get_response = get_response
        self._detector = None

    @property
    def detector(self):
        if self._detector is None:
            from utils.ip_rate_tracker import AttackDetector

            self._detector = AttackDetector()
        return self._detector

    def __call__(self, request):
        # Skip health check paths and test mode (Redis mocks leak into detector)
        if any(request.path.startswith(p) for p in self.SKIP_PATHS):
            return self.get_response(request)
        if getattr(settings, "TEST_DEBUG", False):
            return self.get_response(request)

        # Skip attack detection for authenticated users — legitimate users
        # regularly submit content containing code snippets, template syntax,
        # and HTML that would trigger false positives (e.g. archived web pages).
        if hasattr(request, "user") and request.user.is_authenticated:
            return self.get_response(request)

        try:
            refused = self.refuse(request)
        except Exception as e:
            logging.debug(" ***> Attack detection error: %s" % e)
            refused = False

        if refused:
            data = {"error": "Forbidden", "code": -1}
            return HttpResponse(json.encode(data), status=403, content_type="text/json")

        return self.get_response(request)

    def refuse(self, request):
        """Return whether to refuse a signed-out request, banning its address if it is an attack."""
        from utils.ip_rate_tracker import (
            ATTACK_BANNED_CHECK_TOTAL,
            ATTACK_DETECTED_TOTAL,
        )

        ip = self.detector.get_ip(request)
        if self.detector.is_exempt(ip):
            return False

        # A trap makes a temporary ban permanent, so only a permanent one goes ahead of it.
        ban = self.detector.get_ban(ip)
        is_trap = self.detector.is_trap(request)
        is_refused = ban and not (is_trap and ban != self.detector.PERMANENT_BAN)
        if is_refused and self.detector.is_sign_in(request):
            is_refused = not self.detector.count_sign_in(ip)
        if is_refused:
            ATTACK_BANNED_CHECK_TOTAL.inc()
            logging.user(
                request,
                "~FW~BR~SB BLOCKED ~BT~FR Banned attacker: ~SB%s~SN~FR %s"
                % (ip, request.get_full_path()[:200]),
            )
            return True

        if is_trap:
            attack_type, payload_sample = "trap", request.path
        else:
            attack_type, payload_sample = self.detector.check_request(request)
        if not attack_type:
            return False

        ATTACK_DETECTED_TOTAL.labels(attack_type=attack_type).inc()
        banned_network = self.detector.ban_ip(ip, attack_type, payload_sample, request, permanent=is_trap)
        logging.user(
            request,
            "~FW~BR~SB ATTACK ~BT~FR %s from ~SB%s~SN~FR %s payload=%s"
            % (attack_type, ip, request.get_full_path()[:200], payload_sample[:100]),
        )
        if banned_network:
            ATTACK_DETECTED_TOTAL.labels(attack_type="network").inc()
            logging.user(request, "~FW~BR~SB ATTACK ~BT~FR Banned network: ~SB%s" % banned_network)
        return True


class ScannerTrackingMiddleware:
    """
    Fail2ban-style tracking for vulnerability scanners.

    Tracks 404 responses and suspicious paths (.php, wp-*, etc.) per IP.
    Data is stored in Redis and exposed via Prometheus metrics for Grafana.

    This middleware only tracks; it does not block.
    See utils/ip_rate_tracker.py ScannerTracker for implementation.
    """

    def __init__(self, get_response=None):
        self.get_response = get_response
        self._tracker = None

    @property
    def tracker(self):
        if self._tracker is None:
            from utils.ip_rate_tracker import ScannerTracker

            self._tracker = ScannerTracker()
        return self._tracker

    def __call__(self, request):
        response = self.get_response(request)

        # Track 404 responses
        if response.status_code == 404:
            try:
                self.tracker.track_404(request, request.path)
            except Exception as e:
                logging.debug(" ***> Scanner tracking error: %s" % e)

        return response


class IPRateTrackingMiddleware:
    """
    Track request rates by IP for /reader/* story-fetching endpoints.

    Records IP, user, user agent type, and endpoint for each request.
    Data is stored in Redis and exposed via Prometheus metrics for Grafana.

    IPs exceeding IP_RATE_LIMIT_THRESHOLD (default 500) requests per 5-min
    window are blocked with 429. Controlled by IP_RATE_LIMITING_ENABLED in settings.
    See utils/ip_rate_tracker.py for implementation details.

    process_view also counts every request by address in one-minute windows, by kind
    (RequestRateTracker in utils/ip_rate_tracker.py). Signed-out blurblog and shared-story
    page loads over IP_RATE_LIMIT_ANONYMOUS_PER_MINUTE are blocked with 429. Other signed-out
    requests over it are logged as WOULD BLOCK, and blocked only when
    IP_RATE_LIMITING_ANONYMOUS_ENABLED is also on. Signed-in requests are counted, never limited.
    """

    # Map URL prefixes to endpoint shortcodes
    ENDPOINT_PATTERNS = {
        "/reader/feeds": "feeds",
        "/reader/feed/": "feed",
        "/reader/refresh_feeds": "refresh",
        "/reader/river_stories": "river",
        "/reader/starred_stories": "starred",
        "/reader/read_stories": "read",
    }

    # Health checks and monitoring, which process_view never counts or limits, and SCIM requests (SCIM_PATH_PREFIX).
    UNTRACKED_PATHS = ("/_haproxychk", "/monitor/", "/health-check", SCIM_PATH_PREFIX)

    def __init__(self, get_response=None):
        self.get_response = get_response
        self._tracker = None
        self._request_tracker = None
        self._counting_error_reported_at = 0

    @property
    def tracker(self):
        """Lazy initialization of IPRateTracker."""
        if self._tracker is None:
            from utils.ip_rate_tracker import IPRateTracker

            self._tracker = IPRateTracker()
        return self._tracker

    @property
    def request_tracker(self):
        """Lazy initialization of RequestRateTracker."""
        if self._request_tracker is None:
            from utils.ip_rate_tracker import RequestRateTracker

            self._request_tracker = RequestRateTracker()
        return self._request_tracker

    def get_endpoint(self, path):
        """
        Match request path to endpoint shortcode.
        Returns None if path doesn't match any tracked endpoints.
        """
        for prefix, endpoint in self.ENDPOINT_PATTERNS.items():
            if path.startswith(prefix):
                return endpoint
        return None

    def __call__(self, request):
        endpoint = self.get_endpoint(request.path)

        if endpoint:
            try:
                # One clock read per request: the window the request is counted in, the window
                # it is checked against, and the Retry-After below all come from it, so a
                # 5-minute boundary landing mid-request cannot split them.
                now = datetime.datetime.utcnow()

                # Track the request
                self.tracker.track_request(request, endpoint, now=now)

                # Check if rate limit would be exceeded
                ip = self.tracker.get_ip(request)
                if self.tracker.is_rate_limited(ip, window=self.tracker.get_current_window(now)):
                    full_path = request.get_full_path()
                    user_info = ""
                    if hasattr(request, "user") and request.user.is_authenticated:
                        user_info = " user=%s" % request.user.username

                    # Track this "would be denied" event for soft launch monitoring
                    self.tracker.track_would_be_denied(request, endpoint, now=now)

                    # Log what would have been blocked
                    logging.user(
                        request,
                        "~FY~SB WOULD BLOCK ~SN~FR Rate Limit: ~SB%s~SN~FR %s%s" % (ip, full_path, user_info),
                    )

                    # SOFT LAUNCH: Only block if explicitly enabled
                    if getattr(settings, "IP_RATE_LIMITING_ENABLED", False):
                        logging.user(
                            request,
                            "~FW~BR~SB BLOCKED ~BT~FR Rate Limit: ~SB%s~SN~FR %s%s"
                            % (ip, full_path, user_info),
                        )
                        response = HttpResponse(
                            '{"error": "Rate limit exceeded", "code": -1}',
                            status=429,
                            content_type="application/json",
                        )
                        # The block lasts until the 5-minute window rolls over, so say so
                        # and clients can wait instead of retrying into it. apps/profile/middleware.py
                        response["Retry-After"] = str(self.tracker.seconds_until_next_window(now))
                        return response
            except Exception as e:
                # Don't let tracking errors break the request
                logging.debug(" ***> IP rate tracking error: %s" % e)

        return self.get_response(request)

    def get_request_kind(self, request, view_func):
        """
        Classify a request as a signed-in request, a signed-out blurblog or shared-story page
        load, or any other signed-out request. Views are compared by identity, since their
        decorators rename them.
        """
        # Imported here to avoid import cycles while middleware loads.
        from apps.reader import views as reader_views
        from apps.social import views as social_views
        from utils.ip_rate_tracker import RequestRateTracker

        if hasattr(request, "user") and request.user.is_authenticated:
            return RequestRateTracker.KIND_USER
        if view_func is social_views.load_social_page:
            return RequestRateTracker.KIND_PAGE
        # Same condition that sends a request to load_social_page at the top of
        # apps/reader/views.py index.
        subdomain = getattr(request, "subdomain", None)
        if (
            view_func is reader_views.index
            and request.method == "GET"
            and subdomain
            and subdomain not in reader_views.ALLOWED_SUBDOMAINS
        ):
            return RequestRateTracker.KIND_PAGE
        return RequestRateTracker.KIND_ANONYMOUS

    def process_view(self, request, view_func, view_args, view_kwargs):
        """
        Count every request by address and kind, and refuse signed-out requests over
        IP_RATE_LIMIT_ANONYMOUS_PER_MINUTE where that limit is enforced. Returns None to let the
        view run.
        """
        from utils.ip_rate_tracker import (
            RATE_LIMIT_REFUSED_TOTAL,
            RATE_LIMIT_WOULD_REFUSE_TOTAL,
            RequestRateTracker,
        )

        if request.path.startswith(self.UNTRACKED_PATHS):
            return None
        # Skip test mode, as AttackBanMiddleware does: other tests swap the Redis client for a mock
        if getattr(settings, "TEST_DEBUG", False):
            return None

        try:
            kind = self.get_request_kind(request, view_func)
            count = self.request_tracker.track(request, kind)
        except redis.RedisError as e:
            # Don't let tracking errors break the request
            logging.debug(" ***> Request rate tracking error: %s" % e)
            return None
        except Exception as e:
            # Anything else is a bug in the counting. The request is still served, and Sentry hears
            # about it at most once a minute from each worker.
            if time.time() - self._counting_error_reported_at > 60:
                self._counting_error_reported_at = time.time()
                capture_exception(e)
            return None

        if kind == RequestRateTracker.KIND_USER or count <= settings.IP_RATE_LIMIT_ANONYMOUS_PER_MINUTE:
            return None

        ip = self.request_tracker.get_ip(request)
        # The host and the URL pattern say which page it was. The path and query string can carry
        # tokens, so they stay out of the log.
        route = "%s %s" % (request.get_host(), request.resolver_match.route)
        enforced = settings.IP_RATE_LIMITING_ENABLED and (
            kind == RequestRateTracker.KIND_PAGE or settings.IP_RATE_LIMITING_ANONYMOUS_ENABLED
        )
        if not enforced:
            RATE_LIMIT_WOULD_REFUSE_TOTAL.labels(kind=kind).inc()
            logging.user(
                request,
                "~FY~SB WOULD BLOCK ~SN~FR Rate Limit: ~SB%s~SN~FR %s (%s %s/min)" % (ip, route, count, kind),
            )
            return None

        RATE_LIMIT_REFUSED_TOTAL.labels(kind=kind).inc()
        logging.user(
            request,
            "~FW~BR~SB BLOCKED ~BT~FR Rate Limit: ~SB%s~SN~FR %s (%s %s/min)" % (ip, route, count, kind),
        )
        response = HttpResponse(
            '{"error": "Rate limit exceeded", "code": -1}',
            status=429,
            content_type="application/json",
        )
        response["Retry-After"] = str(self.request_tracker.get_seconds_left_in_window())
        return response
