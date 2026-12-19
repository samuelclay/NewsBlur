"""Search titles, descriptions and questions for NewsBlur's public pages (apps/static/manual_copy.py).

Keyed by url name and read by apps/static/manual.py. A page's title and description become its <title>,
meta description and sharing tags. Its questions render as the visible Questions section and as FAQPage
structured data from the same pairs, so the two cannot drift apart. Answers are plain text.
`image` is a path under media/img for the sharing card.
"""

from django.utils.translation import gettext_lazy as _

COPY = {
    "feature-web-feeds": {
        "title": _("Turn Any Website Into an RSS Feed | NewsBlur Web Feeds"),
        "description": _(
            "Follow any website, even ones that don't publish an RSS feed. NewsBlur reads the page, finds "
            "the stories on it and checks back for new ones."
        ),
        "image": "features/web-feeds.png",
        "faq": (
            (
                _("What sites can I follow with Web Feeds?"),
                _(
                    "Any public web page with a list of items that changes over time: company blogs without RSS, "
                    "changelogs, job boards, government announcements, event listings and product pages."
                ),
            ),
            (
                _("How does NewsBlur turn a web page into an RSS feed?"),
                _(
                    "NewsBlur fetches the page, strips out navigation and boilerplate, and analyzes the HTML. It "
                    "typically finds 3 to 5 story patterns, each with a label, a description and three sample "
                    "stories, so you can pick the one that matches what you want to follow."
                ),
            ),
            (
                _("What if none of the story patterns are right?"),
                _(
                    "Describe a story you are looking for, or type a story title you see on the page, then click "
                    "Re-analyze. NewsBlur analyzes the page again with your hint and reorders the patterns."
                ),
            ),
            (
                _("How often are Web Feeds checked?"),
                _(
                    "On the same schedule as regular feeds. Premium Archive gets fast polling, and Premium Pro "
                    "fetches every feed in your account every 5 to 15 minutes."
                ),
            ),
            (
                _("What happens when the website changes its layout?"),
                _(
                    "After 3 consecutive failed checks, NewsBlur flags the feed as needing re-analysis and shows "
                    "a feed exception indicator. Re-analyze the page with one click to generate new extraction rules."
                ),
            ),
            (
                _("What plan do I need for Web Feeds?"),
                _(
                    "Web Feeds require a Premium Archive ($99 a year) or Premium Pro ($29 a month) subscription."
                ),
            ),
        ),
    },
    "feature-reddit-and-x": {
        "title": _("Reddit RSS Feeds and X (Twitter) Feeds | NewsBlur"),
        "description": _(
            "Follow subreddits, Reddit users and public X (Twitter) profiles as feeds in NewsBlur. Reddit "
            "feeds work on every plan, and X feeds use credits on any plan."
        ),
        "image": "features/x-feeds.png",
        "faq": (
            (
                _("How do I get an RSS feed for a subreddit?"),
                _(
                    "Open Add Site with the + at the bottom of the sidebar and paste the subreddit's address, "
                    "like https://www.reddit.com/r/programming. NewsBlur turns it into a feed on every plan, "
                    "including Free. User profiles, multireddits, comment threads and Reddit search URLs work "
                    "the same way."
                ),
            ),
            (
                _("Why did my Reddit RSS feed stop working?"),
                _(
                    "In October 2026 Reddit started refusing feed requests with 403 and 429 errors and "
                    '"You\'ve been blocked by network security" responses. Since November 10, NewsBlur gets '
                    "Reddit posts from RedListen, so subreddit, user, multireddit, comment and search feeds "
                    "update again without any change on your side."
                ),
            ),
            (
                _("Can I follow r/all or the Reddit front page?"),
                _(
                    "No. Reddit's front page, r/all and r/popular aren't available, and those feeds say so. Hot "
                    "and Top feeds read the same as New."
                ),
            ),
            (
                _("Can I follow X (Twitter) accounts in an RSS reader?"),
                _(
                    "Yes. NewsBlur follows any public X profile on any plan, including Free. Turn on usage "
                    "billing in Account, Usage credits on the web, then paste an x.com or twitter.com profile "
                    "address into Add Site."
                ),
            ),
            (
                _("How much do X feeds cost?"),
                _(
                    "Each X post delivered costs 1 credit, and a credit is 1 cent, so 100 credits is $1. A post "
                    "with photos or video costs 2 credits, a quoted post adds 1 more, and profile lookups and "
                    "empty checks are free. Paid plans spend their included monthly credits first: 10 on "
                    "Premium, 100 on Premium Archive and 1,000 on Premium Pro."
                ),
            ),
        ),
    },
    "feature-newsletters": {
        "title": _("Read Email Newsletters in an RSS Reader | NewsBlur"),
        "description": _(
            "Every NewsBlur account has its own newsletter email address. Subscribe or forward newsletters "
            "to it and each sender becomes a feed beside your RSS feeds."
        ),
        "image": "features/newsletters.png",
        "faq": (
            (
                _("How do I read newsletters in an RSS reader?"),
                _(
                    "In NewsBlur, every account has a unique @newsletters.newsblur.com email address. Subscribe "
                    "to newsletters with it or forward them to it, and each sender appears as its own feed beside "
                    "your RSS feeds."
                ),
            ),
            (
                _("Where do I find my NewsBlur newsletter email address?"),
                _(
                    "Open Manage and choose Email Newsletters, or click Newsletters in Add Site. Your unique "
                    "@newsletters.newsblur.com address is there to copy."
                ),
            ),
            (
                _("Can I read Substack newsletters in NewsBlur?"),
                _(
                    "Yes. Subscribe to the newsletter on Substack with your @newsletters.newsblur.com address and "
                    "new issues arrive as stories in their own feed. Beehiiv, Ghost, Buttondown and any other "
                    "email newsletter work the same way."
                ),
            ),
            (
                _("How do I forward newsletters from Gmail to NewsBlur?"),
                _(
                    "Set up a Gmail auto-forwarding rule that sends your newsletters to your "
                    "@newsletters.newsblur.com address. Each sender then shows up in NewsBlur as its own feed."
                ),
            ),
            (
                _("Do I need a separate newsletter to RSS service?"),
                _(
                    "No. Every NewsBlur account, including Free, comes with its own newsletter address, and the "
                    "newsletters sent to it appear in NewsBlur as feeds."
                ),
            ),
            (
                _("Can I train and search my newsletters?"),
                _(
                    "Yes. Each sender is its own feed, so intelligence training, folders, saved stories, search "
                    "and Listen all work on newsletters the same as on RSS feeds. Search needs Premium, and Listen "
                    "beyond 60-second previews needs Premium Archive or Premium Pro."
                ),
            ),
            (
                _("Are email newsletters free in NewsBlur?"),
                _("Yes. Email newsletters work on every plan, including Free."),
            ),
        ),
    },
    "feature-discover": {
        "title": _("Find RSS Feeds by Topic or Description | NewsBlur"),
        "description": _(
            "Browse over 63,000 blogs, YouTube channels, subreddits, newsletters and podcasts by category, or "
            "describe what you want to read and NewsBlur finds the feeds."
        ),
        "image": "features/describe-tab.jpg",
        "faq": (
            (
                _("How do I find RSS feeds about a topic?"),
                _(
                    "Open Add + Discover Sites from the + at the bottom of the sidebar and type the topic into "
                    "Search. It looks across every feed type, so cooking returns cooking blogs, YouTube "
                    "channels, subreddits and podcasts. You can also browse the Popular tab by category."
                ),
            ),
            (
                _("Does NewsBlur have an RSS feed directory?"),
                _(
                    "Yes. Add + Discover Sites holds over 63,000 real, verified and categorized feeds, including "
                    "14,000 RSS feeds, 32,000 podcasts, 7,300 newsletters, 6,600 subreddits and 2,000 YouTube "
                    "channels. Browsing it is free on every plan."
                ),
            ),
            (
                _("How do I find sites similar to one I already read?"),
                _(
                    "Click Related sites at the top of any feed or folder. It shows a scrolling list of related "
                    "sites with their five most recent stories, so you can try or add one on the spot. Related "
                    "sites are part of Premium."
                ),
            ),
            (
                _("How does Describe find feeds from a description?"),
                _(
                    "An AI model turns your sentence into search phrases, runs them against NewsBlur's index of "
                    "feeds, judges every candidate and its recent headlines against what you wrote, then looks "
                    "on the open web for sites NewsBlur has never seen. Each feed is marked Strong match, Good "
                    "match or Weak match with a sentence saying why."
                ),
            ),
            (
                _("Can I find YouTube channels and podcasts as feeds?"),
                _(
                    "Yes. The YouTube tab has over 2,000 verified channels and the Podcasts tab has 32,000 "
                    "podcasts, sorted by category and genre. Click Try to see the latest videos or episodes, "
                    "then subscribe to read them like any other feed."
                ),
            ),
            (
                _("What plan do I need for Describe?"),
                _(
                    "Describe is part of Premium Archive ($99 a year) and Premium Pro ($29 a month). Browsing "
                    "Add + Discover Sites is free on every plan, and related sites come with Premium."
                ),
            ),
        ),
    },
    "feature-intelligence-training": {
        "title": _("Filter RSS Feeds by Keyword, Author or Topic | NewsBlur"),
        "description": _(
            "Hide stories by keyword, author or tag, highlight the ones you want, and write plain language "
            "rules for text and images. Basic training is free on every plan."
        ),
        "image": "features/training.png",
        "faq": (
            (
                _("How do I filter an RSS feed by keyword?"),
                _(
                    "Open a story and click Train this story, or press t, then Dislike or Hide a word in the "
                    "title. Matching stories are hidden from then on. In Manage Training you can also type a "
                    "keyword before any story with it shows up."
                ),
            ),
            (
                _("Can I hide stories by keyword across all my feeds?"),
                _(
                    "Yes, with Premium Archive or Premium Pro. Set a rule to all sites and it applies to every "
                    "feed you follow, or set it to one folder. On Free and Premium, each rule covers one site."
                ),
            ),
            (
                _("What is the difference between Like, Dislike and Hide?"),
                _(
                    "Like turns matching stories green and shows them in Focus. Dislike hides matching stories "
                    "unless a like also matches. Hide keeps a story hidden even when it matches a like."
                ),
            ),
            (
                _("How do natural language text and image classifiers work?"),
                _(
                    "You describe a topic, or what a story's photos should show, in plain language, and AI "
                    "checks each new story against it. One credit covers 50 stories through a text classifier "
                    "or 10 through an image classifier. Premium includes 10 credits a month, Premium Archive 100 "
                    "and Premium Pro 1,000, and a credit is 1 cent."
                ),
            ),
            (
                _("Can I filter RSS feeds with regular expressions?"),
                _(
                    "Yes, on Premium Pro. Title, author, text and URL rules can be regular expressions, like "
                    "iPhone|iPad|Mac to match any of the three. Matching ignores upper and lower case."
                ),
            ),
            (
                _("Is intelligence training free?"),
                _(
                    "Yes. Like, Dislike and Hide on authors, tags, title words and sites work on every plan, "
                    "including Free, one site at a time. URL rules start at Premium, and full text, folder "
                    "and global training at Premium Archive."
                ),
            ),
        ),
    },
    "feature-ask-ai": {
        "title": _("AI RSS Reader: Ask AI About Any Story | NewsBlur"),
        "description": _(
            "Summarize, fact check and ask follow-up questions about any story in NewsBlur with your choice "
            "of AI model. 100 questions a day on Premium Archive and Pro."
        ),
        "image": "features/ask-ai-models.png",
        "faq": (
            (
                _("How do I ask AI about an article in NewsBlur?"),
                _(
                    "Open the story and click Ask AI in the story toolbar, or tap Ask AI in the iPhone, iPad, Mac "
                    "and Android apps. Pick a summary or a preset question, or type your own, then keep asking "
                    "follow-up questions."
                ),
            ),
            (
                _("Can NewsBlur summarize articles with AI?"),
                _(
                    "Yes. Ask AI summarizes any story in one sentence, as bullet points or as a full paragraph. "
                    "For a summary of your top stories across all your feeds, Daily Briefing writes one on a "
                    "schedule."
                ),
            ),
            (
                _("Which AI models does NewsBlur use?"),
                _(
                    "Ask AI offers Claude Sonnet 5.5, GPT-6 Luna, Gemini 3.8 Flash and Grok 4.7. NewsBlur "
                    "remembers your choice, and Re-ask tries the same question with another model. If you host "
                    "NewsBlur yourself, you can point Ask AI at any OpenAI-compatible server, such as Ollama, "
                    "vLLM, LM Studio or OpenRouter."
                ),
            ),
            (
                _("Can AI fact check a news story?"),
                _(
                    "Fact check this story is one of Ask AI's preset questions. It flags the claims in a story "
                    "that look worth verifying, so you know what to check for yourself."
                ),
            ),
            (
                _("How many Ask AI questions do I get?"),
                _(
                    "Free and Premium accounts get 1 question a week, reset on Sunday. Premium Archive ($99 a "
                    "year) and Premium Pro ($29 a month) include 100 questions a day, reset at midnight in your "
                    "time zone."
                ),
            ),
            (
                _("Does NewsBlur use my reading to train AI?"),
                _(
                    "No. The story and your question go to the AI provider you picked so it can answer. NewsBlur "
                    "doesn't use your reading or your questions to train models or for anything else."
                ),
            ),
            (
                _("Can I turn Ask AI off?"),
                _(
                    "Yes. Open Preferences and turn off Ask AI under Story buttons, and the button disappears "
                    "from the story toolbar."
                ),
            ),
        ),
    },
    "feature-daily-briefing": {
        "title": _("AI Daily News Briefing From Your RSS Feeds | NewsBlur"),
        "description": _(
            "A daily AI summary of the top stories in your own RSS feeds, in sections you choose, delivered "
            "in NewsBlur or by email on your schedule."
        ),
        "image": "features/daily-briefing-summary.png",
        "faq": (
            (
                _("How do I get an AI summary of my RSS feeds every morning?"),
                _(
                    "Click Daily Briefing in the NewsBlur sidebar, choose Daily and Morning, and generate it. A "
                    "new briefing arrives at 8:30 AM in your time zone as a feed in your sidebar, and in your "
                    "inbox too if you turn on email notifications."
                ),
            ),
            (
                _("Can I get a daily email digest of my RSS feeds?"),
                _(
                    "Yes. Turn on email notifications for your Daily Briefing and each one arrives as a formatted "
                    "email with site icons, section icons and classifier pills. It looks right in Gmail, Apple "
                    "Mail and Outlook."
                ),
            ),
            (
                _("Can I schedule when my news summary arrives?"),
                _(
                    "Yes. Choose once, twice or three times a day, or weekly on the day you pick. Briefings "
                    "arrive at 8:30 AM, 12:30 PM and 5:00 PM in your time zone, and a story never repeats across "
                    "briefings on the same day."
                ),
            ),
            (
                _("How does NewsBlur decide what goes in my briefing?"),
                _(
                    "It scores your stories by trending read time, feed engagement, how often you read each "
                    "site, your intelligence training and how recent they are. You choose which of the six "
                    "sections appear and in what order, and you can add up to five keyword sections."
                ),
            ),
            (
                _("Which AI models can write my Daily Briefing?"),
                _(
                    "Claude Sonnet 5.5, GPT-6 Luna, Gemini 3.8 Flash or Grok 4.7, the same choice as Ask AI. "
                    "Story content goes to the provider you pick, and NewsBlur doesn't use your data to train "
                    "models."
                ),
            ),
            (
                _("Does Daily Briefing work in the NewsBlur apps?"),
                _(
                    "Yes. It works on the web and in the iPhone, iPad, Mac and Android apps, where it reads like "
                    "a regular feed. Push notifications for new briefings work on the web, iOS, Mac and Android."
                ),
            ),
            (
                _("What plan do I need for Daily Briefing?"),
                _(
                    "Every plan, including Free, can open Daily Briefing for a preview with a handful of top "
                    "stories. Full briefings with every section, keyword sections and scheduled delivery come "
                    "with Premium Archive ($99 a year) and Premium Pro ($29 a month)."
                ),
            ),
        ),
    },
    "feature-reorganize": {
        "title": _("Organize RSS Feeds Into Folders With AI | NewsBlur"),
        "description": _(
            "Sort hundreds of RSS feeds into cleaner folders with AI. Lock folders you want kept, clear out "
            "dead feeds, approve every move and undo for 30 days."
        ),
        "image": "features/reorganize-review.png",
        "faq": (
            (
                _("How do I organize my RSS feeds into folders?"),
                _(
                    "In NewsBlur you can drag feeds between folders in the feed list, right-click a folder to "
                    "rename it or nest subfolders, or right-click a site and choose Change folders. To sort "
                    "everything at once, Reorganize with AI proposes a new arrangement of all your sites for "
                    "you to approve."
                ),
            ),
            (
                _("Can AI organize my RSS feeds?"),
                _(
                    "Yes. Open Organize Sites, lock the folders you want left alone, choose Tidy, Reorganize or "
                    "Start fresh, and press Propose changes. A proposal for 700 sites takes about a minute and a "
                    "half, and nothing changes until you press Apply."
                ),
            ),
            (
                _("How do I clean up dead RSS feeds?"),
                _(
                    "Reorganize with AI finds sites that are failing to fetch and haven't had a story in six "
                    "months, which start out set to unsubscribe, and sites with no new stories in two years, "
                    "which start out muted. Switch either group, or any single site, to Keep, Mute or "
                    "Unsubscribe before you apply."
                ),
            ),
            (
                _("What can I do when a folder has too many feeds?"),
                _(
                    "Set the slider in Reorganize with AI to the most sites a folder should hold, and the "
                    "proposal splits the folders over it. The setup screen shows which folders are over that "
                    "size now."
                ),
            ),
            (
                _("Can I rename and merge feed folders?"),
                _(
                    "Yes. Right-click a folder in the feed list to rename it. Reorganize with AI in Reorganize "
                    "mode can also add, rename, merge, nest and remove folders, and a renamed or moved folder "
                    "keeps its icon, saved searches and other settings."
                ),
            ),
            (
                _("Can I undo folder changes?"),
                _(
                    "Yes. After you apply a reorganization, Undo puts your folders back for 30 days, until you "
                    "apply another proposal. It brings back muted sites and drops suggested sites, but it can't "
                    "resubscribe you to sites you unsubscribed from. The backup email lists those."
                ),
            ),
            (
                _("What plan do I need for Reorganize with AI?"),
                _(
                    "Anyone, including Free accounts, can ask for one proposal a month and review it. Applying "
                    "a proposal takes Premium Archive ($99 a year) or Premium Pro ($29 a month)."
                ),
            ),
        ),
    },
    "feature-story-clustering": {
        "title": _("Group Duplicate Stories in Your RSS Feeds | NewsBlur"),
        "description": _(
            "When several feeds publish the same story, NewsBlur groups them so you read it once, with the "
            "other versions folded underneath. Free on popular feeds."
        ),
        "image": "features/clustering.png",
        "faq": (
            (
                _("How do I get rid of duplicate stories in my RSS reader?"),
                _(
                    "NewsBlur's story clustering groups the same story from different feeds, so it shows once "
                    "with the other versions folded underneath. It's on by default, and on Premium Archive and "
                    "Premium Pro you can have the duplicates marked as read when you read one."
                ),
            ),
            (
                _("Does NewsBlur deduplicate RSS stories across feeds?"),
                _(
                    "Yes. It groups duplicates instead of deleting them, so the highest-scoring version leads "
                    "and you can still open any other site's version. Clustering runs every time a feed "
                    "updates."
                ),
            ),
            (
                _("How does NewsBlur know two stories are the same?"),
                _(
                    "Title only matching groups titles that are the same once lowercased and stripped of "
                    "punctuation, plus fuzzy matches on overlapping significant words. Title + related also "
                    "searches your feeds for stories about the same event with completely different headlines."
                ),
            ),
            (
                _("Can I mark duplicate stories as read automatically?"),
                _(
                    "Yes, on Premium Archive and Premium Pro. Choose Mark all as read under Story clustering in "
                    "the feed options popover, or tick Mark duplicates as read in Preferences. It's off by "
                    "default."
                ),
            ),
            (
                _("Can I turn story clustering off?"),
                _(
                    "Yes. Choose Keep stories separate in the feed options popover, or Disable story clustering "
                    "in Preferences, and every story appears on its own again."
                ),
            ),
            (
                _("What plan do I need for story clustering?"),
                _(
                    "Free and Premium accounts see clusters on popular feeds that already have cluster data, "
                    "mostly widely subscribed news feeds. Premium Archive ($99 a year) and Premium Pro ($29 a "
                    "month) cluster across all your feeds and unlock every clustering setting."
                ),
            ),
        ),
    },
    "feature-listen": {
        "title": _("Listen to RSS Feeds and Articles Read Aloud | NewsBlur"),
        "description": _(
            "Press Listen on any story and NewsBlur reads it aloud in 21 languages, with podcasts in the "
            "same Up Next queue on the web, iPhone, iPad, Mac and Android."
        ),
        "image": "features/listen.jpg",
        "faq": (
            (
                _("Can an RSS reader read articles aloud?"),
                _(
                    "Yes. Press Listen on any story in NewsBlur, or the y key on the web, and it reads the "
                    "headline and then each paragraph, highlighting it as it goes. When the story ends, the "
                    "next one starts."
                ),
            ),
            (
                _("Can I listen to my newsletters?"),
                _(
                    "Yes. Newsletters sent to your NewsBlur address are stories like any other, so the Listen "
                    "button reads them aloud. If a feed only publishes a summary, Listen fetches the full "
                    "article and reads that."
                ),
            ),
            (
                _("Does NewsBlur have a podcast player?"),
                _(
                    "Yes. Podcast episodes in your feeds play in NewsBlur's player with Play, Play Next and "
                    "Play Last, in the same Up Next queue as Listen. Your place is saved to your account, and "
                    "podcast playback works on every plan, including Free."
                ),
            ),
            (
                _("Which voices does Listen use?"),
                _(
                    "Voices from ElevenLabs. Each of NewsBlur's 21 languages has ten recommended voices, and "
                    "you can search the rest by gender, age, accent and style. Speed goes from 0.5× to 3× "
                    "without changing the pitch."
                ),
            ),
            (
                _("Can Listen play over my music?"),
                _(
                    "Yes, on iPhone, iPad and Android. Turn on Play over other audio in Now Playing, and Listen "
                    "reads over Apple Music or Spotify, lowering the music while it speaks. On the Mac, apps "
                    "already play over each other."
                ),
            ),
            (
                _("How much listening is included?"),
                _(
                    "Free and Premium accounts get 60-second previews. Premium Archive ($99 a year) includes "
                    "1 hour a month, Premium Archive Extra ($159 a year) 10 hours a month, and Premium Pro "
                    "($29 a month) 10 hours a week. Audio that has already been made doesn't count."
                ),
            ),
            (
                _("Does Listen keep playing with the screen off?"),
                _(
                    "Yes. On iPhone, iPad and Android it keeps going when you lock your phone or switch apps, "
                    "with controls on the lock screen, in Control Center and in Android's media controls. "
                    "Headphone buttons play and pause."
                ),
            ),
        ),
    },
    "feature-saved-stories": {
        "title": _("Save Articles to Read Later in Your RSS Reader | NewsBlur"),
        "description": _(
            "Save any story from your RSS feeds to read later. Highlight passages, keep private notes, "
            "and on Premium sort stories with tags that each have an RSS feed."
        ),
        "image": "features/saved.png",
        "faq": (
            (
                _("Can I save articles to read later in NewsBlur?"),
                _(
                    "Yes. Press Save on any story, or s on the keyboard, and it goes into Saved Stories in "
                    "your feed list. Saving works on every plan, including Free."
                ),
            ),
            (
                _("Is there a limit on saved stories?"),
                _(
                    "No. Save as many stories as you want. They're never deleted, even if you change plans, "
                    "and your highlights and private notes stay with them."
                ),
            ),
            (
                _("How do I tag saved stories?"),
                _(
                    "On Premium and up, type tags in the box that opens when you save. A new save starts with "
                    "its site's folder names as tags, and a button adds the tags the site gave the story."
                ),
            ),
            (
                _("Can I highlight text in articles?"),
                _(
                    "Yes. Select text in any story and choose Highlight. Stories with highlights are collected "
                    "under a Highlights tag, and you can keep a private note on any saved story."
                ),
            ),
            (
                _("Can I get an RSS feed of my saved stories?"),
                _(
                    "Yes, on Premium and up. Every tag has its own RSS feed, so you can share a collection or "
                    "send it to IFTTT, Zapier or another reader."
                ),
            ),
            (
                _("How do I export my saved stories?"),
                _(
                    "Use a tag's RSS feed, or connect IFTTT or Zapier to send saved or tagged stories to "
                    "Instapaper, Readwise, Notion or Evernote. Reading apps that sync with NewsBlur, and the "
                    "NewsBlur API, see the same saved stories."
                ),
            ),
            (
                _("What plan do I need?"),
                _(
                    "Saving, highlights and private notes work on every plan, including Free. Tags, an RSS feed "
                    "for each tag and searching your saved stories need Premium ($36 a year) or higher."
                ),
            ),
        ),
    },
    "feature-youtube": {
        "title": _("YouTube RSS Feeds: Follow Channels and Playlists | NewsBlur"),
        "description": _(
            "Follow any YouTube channel or playlist as an RSS feed and watch each new video in NewsBlur, "
            "with captions and a mini player. Free on every plan."
        ),
        "image": "features/youtube-tab.webp",
        "faq": (
            (
                _("How do I get an RSS feed for a YouTube channel?"),
                _(
                    "Paste the channel's address, like youtube.com/@name or youtube.com/channel/ followed by its "
                    "ID, into Add Site in NewsBlur. NewsBlur turns it into a feed and each new video arrives as a "
                    "story. YouTube's own feed address works too."
                ),
            ),
            (
                _("Can I follow a YouTube playlist by RSS?"),
                _(
                    "Yes. Paste the playlist's address, the one with playlist?list= in it, into Add Site. Each "
                    "video added to the playlist shows up as a new story."
                ),
            ),
            (
                _("Can I watch YouTube videos in my RSS reader?"),
                _(
                    "Yes. Every video story in NewsBlur has the YouTube player in it, with the video's length, "
                    "view count and description. On the web, the mini media player keeps a video playing while "
                    "you read other stories."
                ),
            ),
            (
                _("Do I need a YouTube account to follow channels?"),
                _(
                    "No. NewsBlur fetches each channel's new videos for you, so following a channel only takes a "
                    "NewsBlur account."
                ),
            ),
            (
                _("How do I turn on captions for YouTube videos?"),
                _(
                    "Open Preferences, choose Stories and check YouTube Captions. Every YouTube video in your "
                    "stories then starts with captions showing, as long as the video has them."
                ),
            ),
            (
                _("Can I hide short videos from a YouTube channel?"),
                _(
                    "Yes. NewsBlur tags every video under three minutes with short video. Hide that tag in the "
                    "intelligence trainer and those videos stay hidden. On Premium Archive and Premium Pro, one "
                    "rule can cover every channel you follow."
                ),
            ),
            (
                _("Is following YouTube channels free?"),
                _(
                    "Yes. YouTube channels and playlists work on every plan, including Free, and each one counts "
                    "as one site. Free follows up to 64 sites, Premium ($36 a year) 1,024 and Premium Archive "
                    "($99 a year) 4,096."
                ),
            ),
        ),
    },
    "feature-import": {
        "title": _("Import OPML Into an RSS Reader, Export Anytime | NewsBlur"),
        "description": _(
            "Move your RSS feeds and folders to NewsBlur from Feedly, Inoreader or any reader with an OPML "
            "file, and download an OPML backup any time. Free on every plan."
        ),
        "image": "features/opml.png",
        "faq": (
            (
                _("How do I import an OPML file into NewsBlur?"),
                _(
                    "On the web, open the Manage menu, choose Import or upload sites and click Upload OPML File. "
                    "NewsBlur adds your sites and folders in the background and emails you when the import is "
                    "done."
                ),
            ),
            (
                _("How do I switch from Feedly to another RSS reader?"),
                _(
                    "In Feedly, open Settings, then Organize Sources, and click Export OPML. Upload that file in "
                    "NewsBlur under Manage, Import or upload sites, and your feeds and folders come over."
                ),
            ),
            (
                _("How do I export my Inoreader subscriptions as OPML?"),
                _(
                    "In Inoreader, open Preferences, then Import/Export, and click Export Subscriptions to save "
                    "an .opml file. Upload it in NewsBlur under Manage, Import or upload sites."
                ),
            ),
            (
                _("What is an OPML file?"),
                _(
                    "A plain text file that lists your RSS subscriptions and the folders they're in. Almost every "
                    "RSS reader can export one and import one, which is how you move your feeds from one reader "
                    "to another."
                ),
            ),
            (
                _("Do my folders come over when I import?"),
                _(
                    "Yes, including folders inside folders and any names you gave your sites. A folder with the "
                    "same name as one you already have merges into it, and a site you already follow isn't added "
                    "twice."
                ),
            ),
            (
                _("How do I export my feeds from NewsBlur?"),
                _(
                    "Open Account or Preferences and click Download OPML next to Backup your sites. The file "
                    "holds every site you follow and every folder, ready for any other reader or to keep as a "
                    "backup."
                ),
            ),
            (
                _("Can I import OPML on my iPhone or Android phone?"),
                _(
                    "Yes. The setup screen for a new account in the iPhone, iPad and Android apps starts with "
                    "Import OPML. With an account already, open Import or upload sites from the iOS menu or "
                    "Import and feed bundles from the Android menu."
                ),
            ),
            (
                _("Is OPML import and export free?"),
                _(
                    "Yes, on every plan, including Free. Free follows up to 64 sites, and every new account "
                    "starts with a 30 day Premium trial that follows up to 1,024, with no credit card."
                ),
            ),
        ),
    },
    "feature-archive": {
        "title": _("RSS Reader That Keeps Every Story Forever | NewsBlur"),
        "description": _(
            "Premium Archive keeps every story from every feed you follow, forever. Back-fill older stories, "
            "filter by date and keep stories unread as long as you like."
        ),
        "image": "features/archive.png",
        "faq": (
            (
                _("Is there an RSS reader that keeps all stories?"),
                _(
                    "Yes. NewsBlur Premium Archive keeps every story from every site you follow, forever, and "
                    "back-fills the older stories a feed makes available when you subscribe. Stories never expire."
                ),
            ),
            (
                _("How long does NewsBlur keep stories unread?"),
                _(
                    "14 days on Free and 30 days on Premium. On Premium Archive and Premium Pro you choose 1 to "
                    "365 days for each feed or folder, or Never, so stories stay unread forever."
                ),
            ),
            (
                _("How far back does the archive go?"),
                _(
                    "When you subscribe to a feed, NewsBlur back-fills its entire available history. Going "
                    "forward, every story is kept forever."
                ),
            ),
            (
                _("Can NewsBlur back-fill old stories from a feed?"),
                _(
                    "Yes, on Premium Archive and Premium Pro. NewsBlur asks for a feed's older pages, which works "
                    "for WordPress and a few other blogging tools, and follows the older page links some feeds "
                    "publish under RFC 5005. When it's done, you get an email showing how much your archive grew."
                ),
            ),
            (
                _("Can I see stories from a specific date?"),
                _(
                    "Yes. Open the feed options popover and set Filter by date range: a Newer date, an Older "
                    "date or both, or a quick 1d, 1w, 1m or 1y. It works on feeds, folders, saved stories and "
                    "read stories."
                ),
            ),
            (
                _("What happens if I downgrade from Archive?"),
                _(
                    "Your unread window returns to 30 days on Premium or 14 days on Free, and date range filters "
                    "and back-filling pause. Stories already in your archive are kept and available again if you "
                    "re-upgrade, and your feeds and saved stories are never deleted."
                ),
            ),
            (
                _("What plan do I need for Story Archive?"),
                _("Story Archive needs Premium Archive ($99 a year) or Premium Pro ($29 a month)."),
            ),
        ),
    },
    "feature-search": {
        "title": _("RSS Reader With Full-Text Search Across Feeds | NewsBlur"),
        "description": _(
            "Search the full text of every story in your RSS feeds, folders and saved stories, save any "
            "search as a feed, and reach back through your whole archive."
        ),
        "image": "features/search.jpg",
        "faq": (
            (
                _("Is there an RSS reader with full-text search?"),
                _(
                    "Yes. NewsBlur searches the titles, full text, authors and tags of the stories in a site, a "
                    "folder or all your sites at once. Search is part of Premium ($36 a year) and every plan "
                    "above it."
                ),
            ),
            (
                _("How do I search across all my feeds?"),
                _(
                    "Open All Site Stories and type in the search bar at the top, or press /. Open a folder or a "
                    "single site first to search just that."
                ),
            ),
            (
                _("Can I search for a phrase?"),
                _(
                    "Yes. You can search by a keyword, a phrase or a combination of words, within a single site, "
                    "a folder or everything you follow."
                ),
            ),
            (
                _("How do I find an old article in my RSS reader?"),
                _(
                    "On Premium Archive ($99 a year) and Premium Pro ($29 a month), every story ever archived is "
                    "searchable, and you can add a date range to narrow the results. On Premium, search covers "
                    "your recent stories."
                ),
            ),
            (
                _("Can I search saved stories?"),
                _("Yes. Saved stories and their tags are searchable on Premium and every plan above it."),
            ),
            (
                _("Can I save a search as a feed?"),
                _(
                    "Yes. Click Save Search above the results and the search becomes a feed under Saved "
                    "Searches in your feed list. It updates on its own as new stories match."
                ),
            ),
            (
                _("What plan do I need for search?"),
                _(
                    "Full-text search requires Premium ($36 a year) or higher. Premium Archive and Premium Pro "
                    "search every story ever archived, with date range filters."
                ),
            ),
        ),
    },
    "feature-native-apps": {
        "title": _("RSS Reader App for iPhone, iPad, Mac and Android | NewsBlur"),
        "description": _(
            "Native NewsBlur apps for iPhone, iPad, Mac and Android, plus a mobile web reader. Read offline, "
            "add widgets and stay in sync on every device. Free to download."
        ),
        "image": "features/ios-ipad-magazine.png",
        "faq": (
            (
                _("Which platforms have native NewsBlur apps?"),
                _(
                    "NewsBlur has native apps for iPhone, iPad, Mac and Android, currently version 17. On a "
                    "phone's browser, newsblur.com switches to a mobile reader at 768 pixels wide or narrower, "
                    "with no separate /m/ site."
                ),
            ),
            (
                _("Is there an RSS reader that syncs across devices?"),
                _(
                    "Yes. Sign in to NewsBlur on the web, iPhone, iPad, Mac and Android with the same account, "
                    "and live updates keep your feeds, folders, training and saved stories in sync everywhere."
                ),
            ),
            (
                _("Are the apps free?"),
                _(
                    "Yes. The iPhone, iPad, Mac and Android apps are free to download, and your plan carries "
                    "across every device. Free accounts follow up to 64 sites."
                ),
            ),
            (
                _("Do the apps work offline?"),
                _(
                    "Yes. Stories download in the background so you can read offline, and what you read and "
                    "save syncs automatically when you reconnect."
                ),
            ),
            (
                _("Is there a mobile website?"),
                _(
                    "Yes. Open newsblur.com on any phone and it switches to a mobile version with sliding "
                    "screens, swiping between stories and your browser's back gesture. There's nothing to "
                    "install."
                ),
            ),
            (
                _("Can I use third-party apps instead?"),
                _(
                    "Yes. NewsBlur's open API lets Reeder, NetNewsWire, ReadKit, Unread, lire and Fiery Feeds "
                    "sync with your account, on every plan including Free."
                ),
            ),
            (
                _("Are the native apps open source?"),
                _(
                    "Yes. NewsBlur's iPhone, iPad, Mac and Android apps are open source and developed on GitHub."
                ),
            ),
        ),
    },
    "feature-mcp": {
        "title": _("RSS MCP Server: Connect Claude and AI Agents | NewsBlur"),
        "description": _(
            "Connect Claude, Codex, Cursor or any MCP client to your RSS feeds at https://newsblur.com/mcp/. "
            "28 tools to read, save, search and train, with OAuth sign in."
        ),
        "image": "features/mcp-stories.png",
        "faq": (
            (
                _("What is MCP?"),
                _(
                    "The Model Context Protocol is an open standard for connecting AI agents to external tools "
                    "and data. It lets Claude, Codex, and other AI assistants interact with NewsBlur on your "
                    "behalf."
                ),
            ),
            (
                _("How do I connect Claude to my RSS feeds?"),
                _(
                    "In Claude Code, run claude mcp add --transport http newsblur https://newsblur.com/mcp/. In "
                    "Claude Desktop, add a newsblur server with the URL https://newsblur.com/mcp/ to "
                    "claude_desktop_config.json under mcpServers. On first use, a browser window opens for you "
                    "to log in and authorize access."
                ),
            ),
            (
                _("What can an AI agent do with my NewsBlur?"),
                _(
                    "The MCP server exposes 28 tools: read stories and read history, save and tag articles, mark "
                    "stories read, train intelligence classifiers, manage per-feed notifications, search your "
                    "Reading Archive, browse shared and trending stories, and subscribe to new feeds."
                ),
            ),
            (
                _("Is my data safe?"),
                _(
                    "The MCP server uses OAuth 2.0, the same authentication used by third-party apps. You "
                    "authorize access through your browser, and you can revoke access at any time. The MCP "
                    "server never stores your credentials."
                ),
            ),
            (
                _("What plan do I need?"),
                _(
                    "MCP server access requires a Premium Archive ($99/year) or Premium Pro ($29/month) "
                    "subscription."
                ),
            ),
            (
                _("Troubleshooting: 'Authorization with the MCP server failed'"),
                _(
                    "Check three things: your account has an active Premium Archive or Premium Pro subscription, "
                    "the server URL is https://newsblur.com/mcp/ with the trailing slash, and you've removed and "
                    "re-added the connector so your client completes a fresh OAuth 2.0 login in the browser."
                ),
            ),
            (
                _("Should I use the MCP server or the CLI skill?"),
                _(
                    "If your tool supports skills, use the NewsBlur CLI skill, which returns formatted text and "
                    "used about a third of the tokens in testing. If your tool only supports MCP, use the MCP "
                    "server."
                ),
            ),
            (
                _("Want more MCP features?"),
                _(
                    "Have an idea for a new tool or workflow? Post it on the NewsBlur support forum at "
                    "forum.newsblur.com and we'll consider it for a future release."
                ),
            ),
        ),
    },
    "feature-cli": {
        "title": _("Command-Line RSS Reader: The NewsBlur CLI | NewsBlur"),
        "description": _(
            "Read, search and script your RSS feeds from the terminal with 25 commands, --json output for "
            "jq, a readonly mode for AI agents and an AI skill."
        ),
        "image": "features/mcp-cli.png",
        "faq": (
            (
                _("Is there a command-line RSS reader?"),
                _(
                    "Yes. Install the NewsBlur CLI with uv pip install newsblur-cli or pip install newsblur-cli, "
                    "log in with newsblur auth login, and newsblur stories list shows your unread stories. It "
                    "needs Premium Archive or Premium Pro."
                ),
            ),
            (
                _("How does authentication and readonly safety mode work?"),
                _(
                    "Running newsblur auth login opens your browser for OAuth authorization, storing your token "
                    "locally at ~/.config/newsblur/. Turn on newsblur auth readonly --on to block all write "
                    "commands (saving, sharing, training, subscribing, marking read). Turning readonly off logs "
                    "you out and requires browser re-authentication."
                ),
            ),
            (
                _("Can I get my RSS stories as JSON?"),
                _(
                    "Yes. Every command supports --json for structured output you can pipe to jq or use in "
                    "scripts, and --raw for unformatted text."
                ),
            ),
            (
                _("What plan do I need?"),
                _(
                    "CLI access requires a Premium Archive ($99/year) or Premium Pro ($29/month) "
                    "subscription."
                ),
            ),
            (
                _("Can I use it with a self-hosted instance?"),
                _(
                    "Yes. Pass --server https://your-instance.com to any command, or set the NEWSBLUR_SERVER "
                    "environment variable."
                ),
            ),
            (
                _("What's the difference between the CLI and the MCP server?"),
                _(
                    "The CLI (newsblur-cli) is a standalone terminal tool with 25 commands, structured --json "
                    "output, and a readonly safety mode for scripts and local agents. The hosted MCP server at "
                    "https://newsblur.com/mcp/ exposes 28 tools directly to AI clients like Claude and Codex, "
                    "including Reading Archive search, shared and trending stories, and notification management."
                ),
            ),
            (
                _("How do I teach my AI agent the CLI?"),
                _(
                    "Run npx skills add samuelclay/newsblur-cli-skill. The skill gives your agent full knowledge "
                    "of every command and flag, and works with Claude Code, Cursor, Windsurf and any tool that "
                    "supports the Skills standard."
                ),
            ),
            (
                _("Want more CLI features?"),
                _(
                    "Have an idea for a new command or workflow? Post it on the NewsBlur support forum at "
                    "forum.newsblur.com and we'll consider it for a future release."
                ),
            ),
        ),
    },
    "privacy": {
        "title": _("Privacy Policy | NewsBlur"),
        "description": _("NewsBlur Privacy Policy. How we handle your data and protect your privacy."),
    },
    "tos": {
        "title": _("Terms of Service | NewsBlur"),
        "description": _("NewsBlur Terms of Service."),
    },
    "features": {
        "title": _("NewsBlur Features: Everything the RSS Reader Does"),
        "description": _(
            "Every NewsBlur feature: RSS, newsletter, YouTube, Reddit and X feeds, training, AI, search, the "
            "story archive, and apps for iPhone, iPad, Mac and Android."
        ),
        "image": "features/training.png",
        "faq": (
            (
                _("What can NewsBlur do?"),
                _(
                    "NewsBlur follows RSS feeds, websites without feeds, email newsletters, YouTube channels, "
                    "Reddit and X, and puts them all in one place. You train it to highlight the stories you want "
                    "and hide the rest, and it can search, save, archive and read stories aloud. It runs on the "
                    "web, iPhone, iPad, Mac and Android."
                ),
            ),
            (
                _("Which NewsBlur features are free?"),
                _(
                    "The free plan follows 64 sites and includes RSS, Reddit and YouTube feeds, email newsletters, "
                    "X feeds with usage billing, training with Like, Dislike and Hide, saved stories, blurblog "
                    "sharing and every app. New accounts get a 30 day Premium trial with no credit card."
                ),
            ),
            (
                _("Does NewsBlur have keyboard shortcuts?"),
                _(
                    "Yes. Press ? on the web to see every shortcut: j and k move between stories, n and p jump to "
                    "the next and previous unread story, s saves, shift+s shares and t trains. On Premium you can "
                    "change any key, or switch to the keys of Google Reader, Feedly, Inoreader or Vim."
                ),
            ),
            (
                _("Does NewsBlur have a dark mode?"),
                _(
                    "Yes. The web has Light, Warm, Gray and Dark themes, plus Auto, which switches between a light "
                    "and a dark theme you pick. Auto follows your system appearance on the web, iOS, Mac and "
                    "Android."
                ),
            ),
            (
                _("Can NewsBlur notify me when a site posts a new story?"),
                _(
                    "Yes, on Premium and up. Turn on notifications for a site to hear about new stories in the "
                    "browser, by email or on iOS, Mac and Android, for every story or only the ones your training "
                    "likes. Premium Archive and Premium Pro can also notify you when a story matches one training "
                    "rule."
                ),
            ),
            (
                _("Can I read the full article when a feed only shows a summary?"),
                _(
                    "Yes. Text view, on Premium and up, fetches the full story from the original website and shows "
                    "it in NewsBlur with clean formatting. Original Site view, on every plan, shows the website "
                    "itself inside NewsBlur."
                ),
            ),
            (
                _("Can I see what changed in an article after it was published?"),
                _(
                    "Yes. Track Changes shows how a story was revised after it was first published, with additions "
                    "in green and removals in red. It helps with developing news stories, corrected articles and "
                    "product announcements."
                ),
            ),
            (
                _("How do I share stories with friends in NewsBlur?"),
                _(
                    "Share a story, with your own comment if you like, and it goes on your blurblog, a public page "
                    "anyone can follow on the web or by RSS. Follow friends to see what they share and comment on "
                    "their stories. On Premium you can make your blurblog private."
                ),
            ),
        ),
    },
    "what-is-rss": {
        "title": _("What Is an RSS Feed? How RSS Readers Work | NewsBlur"),
        "description": _(
            "An RSS feed is a file a website updates every time it publishes. Learn how RSS readers work, how "
            "to find a site's feed and how to follow a site without one."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("Are RSS feeds free?"),
                _(
                    "Yes. RSS is an open web standard, and following a feed costs nothing. NewsBlur's free plan "
                    "follows up to 64 sites, new accounts get a 30 day Premium trial, and Premium is $36 a year for "
                    "up to 1,024 sites, full-text search and River of News."
                ),
            ),
            (
                _("Does every website have an RSS feed?"),
                _(
                    "Most blogs, news sites, podcasts, Substacks and YouTube channels publish an RSS or Atom feed, "
                    "but some sites don't. On Premium Archive and Premium Pro, Web Feeds analyzes any public web "
                    "page and finds 3 to 5 story patterns, so you can follow it like a feed."
                ),
            ),
            (
                _("How do I find a website's RSS feed URL?"),
                _(
                    "Usually you don't need to. Paste the site's regular address into Add Site in NewsBlur and it "
                    "finds the RSS or Atom feed for you, or browse over 63,000 sites in Add + Discover Sites."
                ),
            ),
            (
                _("What is the difference between RSS and Atom?"),
                _(
                    "Both are formats a website uses to publish a feed of its new posts. NewsBlur reads both, so "
                    "you can paste a site's address without checking which one it uses."
                ),
            ),
            (
                _("What is an RSS subscription or OPML file?"),
                _(
                    "Subscribing to a feed tells your reader to check that site for new posts. An OPML file is a "
                    "list of all your subscriptions and folders that any reader can import, so you can move between "
                    "readers. In NewsBlur, upload one from the Manage menu under Import or upload sites, and "
                    "download yours with Download OPML in Account or Preferences."
                ),
            ),
            (
                _("Can I sync RSS feeds across web, mobile web, iPhone, iPad, Mac and Android?"),
                _(
                    "Yes. NewsBlur keeps your sites, unread counts, saved stories and training in sync on the web, "
                    "the mobile web, the iPhone, iPad, Mac and Android apps, and third-party apps like Reeder, "
                    "NetNewsWire, Unread and ReadKit."
                ),
            ),
            (
                _("Can I read email newsletters alongside RSS feeds?"),
                _(
                    "Yes. Every NewsBlur account, including Free, has its own @newsletters.newsblur.com address. "
                    "Newsletters sent to it arrive as feeds beside your RSS feeds and stay out of your inbox."
                ),
            ),
        ),
    },
    "faq": {
        "title": _("NewsBlur FAQ: Feeds, Training, AI, Apps and Plans"),
        "description": _(
            "Answers to common NewsBlur questions: importing OPML, how often feeds update, training, Ask AI, "
            "the apps, and how to change or cancel your subscription."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (),
    },
    "integrations": {
        "title": _("NewsBlur Integrations: Reeder, IFTTT, Zapier, MCP and API"),
        "description": _(
            "Read NewsBlur in Reeder, NetNewsWire and other apps, send stories on with IFTTT and Zapier, and "
            "connect AI agents and your code with the MCP server and API."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("Which third-party RSS apps work with NewsBlur?"),
                _(
                    "Reeder, ReadKit, Unread, NetNewsWire, Fiery Feeds, lire and other readers sync with NewsBlur "
                    "through its open API, on every plan including Free. Your subscriptions, read stories, saved "
                    "stories and training stay in sync between them and NewsBlur's own apps."
                ),
            ),
            (
                _("Does Reeder or NetNewsWire sync with NewsBlur?"),
                _(
                    "Yes. Both apps support NewsBlur's sync API, so you can read your NewsBlur sites in them on any "
                    "plan, including Free, and what you read stays in sync with NewsBlur."
                ),
            ),
            (
                _("Does NewsBlur work with IFTTT and Zapier?"),
                _(
                    "Yes, on every plan. Connect NewsBlur to dozens of other services and send saved or focused "
                    "stories to Readwise, Instapaper, Notion, Slack, email or a webhook when new stories arrive or "
                    "match your training."
                ),
            ),
            (
                _("How do I send RSS stories to Slack?"),
                _(
                    "Use IFTTT or Zapier with NewsBlur. A trigger can watch a saved story tag, a blurblog, a folder "
                    "or a site, or only your unread focus stories, and send each new story to Slack. Both work on "
                    "every NewsBlur plan."
                ),
            ),
            (
                _("Does NewsBlur support OPML import and export?"),
                _(
                    "Yes, on every plan including Free. Open the Manage menu, choose Import or upload sites, then "
                    "Upload OPML File to bring in a file from Feedly, Inoreader, Feedbin or any other reader. To "
                    "export, click Download OPML in Account or Preferences."
                ),
            ),
            (
                _("Does NewsBlur have an API and self-serve OAuth?"),
                _(
                    "Yes. NewsBlur's REST API is free on every plan and documented at newsblur.com/api. Registering "
                    "OAuth applications needs Premium Pro, and the people who connect their accounts to your app "
                    "can be on any plan, including Free."
                ),
            ),
            (
                _("Can I connect NewsBlur to Claude or other AI agents?"),
                _(
                    "Yes. On Premium Archive and Premium Pro, NewsBlur runs a hosted MCP server at "
                    "https://newsblur.com/mcp/ with 28 tools and OAuth 2.0 sign-in for Claude, Cursor, Windsurf, "
                    "Codex and other MCP clients, plus a standalone CLI."
                ),
            ),
            (
                _("Can I export RSS feeds from my saved stories or trained folders?"),
                _(
                    "Yes. Every saved story tag has its own RSS feed on Premium and up, and Premium Archive and "
                    "Premium Pro can also export the trained stories of any folder as an RSS feed."
                ),
            ),
        ),
    },
    "api": {
        "title": _("NewsBlur API Documentation: REST API for RSS Feeds"),
        "description": _(
            "Documentation for NewsBlur's open source REST API: sites, stories, unread counts, saved stories "
            "and classifiers. No API key needed, with self-serve OAuth apps."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("Does NewsBlur have an API?"),
                _(
                    "Yes. NewsBlur has an open source REST API for a reader's sites, folders, unread counts, "
                    "stories, saved stories and intelligence classifiers. NewsBlur's own apps use it, it works on "
                    "every plan, and it needs no API key, though every request must be signed in."
                ),
            ),
            (
                _("How do I authenticate with the NewsBlur API?"),
                _(
                    "Either send a username and password to POST /api/login and pass the newsblur_sessionid "
                    "cookie it sets with every request, or use OAuth: start at /oauth/authorize, get a token from "
                    "/oauth/token, and send it in the Bearer HTTP header with every request."
                ),
            ),
            (
                _("How do I register a NewsBlur OAuth application?"),
                _(
                    "With Premium Pro, open Account on the web, choose OAuth applications and create a new one "
                    "with your app's name, website and redirect URL. You get a client ID and secret right away; "
                    "copy the secret, because NewsBlur shows it once. People who connect can use any plan."
                ),
            ),
            (
                _("How do I get unread stories from the NewsBlur API?"),
                _(
                    "Call GET /reader/unread_story_hashes for the story hashes of every unread story, then fetch "
                    "the stories with GET /reader/river_stories, passing up to 100 hashes as h parameters. To read "
                    "one site, call GET /reader/feed/:id with read_filter=unread."
                ),
            ),
            (
                _("Does the NewsBlur API have rate limits?"),
                _(
                    "The API guidelines ask you to be considerate and not hammer NewsBlur's servers. Poll "
                    "/reader/refresh_feeds for unread counts no more than once a minute. Apps that break the "
                    "spirit of the guidelines can be blocked without advance warning."
                ),
            ),
            (
                _("Can I use NewsBlur as the RSS reader API for my app?"),
                _(
                    "Yes. NewsBlur fetches every site for you, and your app reads the results through the API: "
                    "sites and folders, unread counts, stories and the original text. Reeder, NetNewsWire and "
                    "other readers sync with NewsBlur this way."
                ),
            ),
            (
                _("Can I use the NewsBlur API in a commercial app?"),
                _(
                    "Yes. You can charge for an app or service that uses the API, as long as it cites NewsBlur as "
                    "the source of its data. You can't sell advertising against data from NewsBlur's API."
                ),
            ),
        ),
    },
    "pricing": {
        "title": _("NewsBlur Pricing and Plans: Free, Premium, Archive and Pro"),
        "description": _(
            "NewsBlur is free for 64 sites. Premium is $36 a year, Premium Archive $99 a year and Premium Pro "
            "$29 a month. New accounts get a 30 day Premium trial."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("Is NewsBlur free? What are the free tier limits?"),
                _(
                    "Yes. The free plan follows up to 64 sites, with real-time RSS updates, training on each site "
                    "including Hide, email newsletters, Reddit feeds, X feeds with usage billing, podcast playback "
                    "and 60-second Listen previews, blurblog sharing, 21 languages, and the web, mobile web, iOS, "
                    "iPad, macOS and Android apps. Every new account also starts with a free 30 day trial of "
                    "NewsBlur Premium."
                ),
            ),
            (
                _("Can I try premium features before paying?"),
                _(
                    "Yes. Every new account starts with a free 30 day Premium trial with no credit card required. "
                    "You get every Premium feature during the trial."
                ),
            ),
            (
                _("Can I switch between plans?"),
                _(
                    "Yes. You can upgrade or downgrade at any time, and an upgrade is prorated so you only pay the "
                    "difference. Heavy Listen users on Premium Archive can also choose Premium Archive Extra, $159 "
                    "a year, for 10 hours a month of Listen."
                ),
            ),
            (
                _("What happens to my data if I downgrade?"),
                _(
                    "Your feeds and saved stories are never deleted. If you downgrade from Premium Archive, your "
                    "unread window returns to 30 days on Premium or 14 days on Free, date range filtering and "
                    "permanent back-fill pause, and archived stories remain available if you upgrade again. If you "
                    "follow more sites than a lower plan allows, you'll be asked to mute the extra ones."
                ),
            ),
            (
                _("What payment methods do you accept?"),
                _(
                    "All major credit cards through Stripe (Visa, Mastercard, American Express and Discover), "
                    "PayPal, Apple App Store in-app purchases and Google Play."
                ),
            ),
            (
                _("Can I import my feeds from another reader?"),
                _(
                    "Yes. Open the Manage menu, choose Import or upload sites and upload an OPML file. NewsBlur "
                    "brings over your feeds and folders from Feedly, Inoreader, Feedbin, Google Reader archives or "
                    "any other RSS reader in seconds."
                ),
            ),
            (
                _("Is there a self-hosted option?"),
                _(
                    "Yes. NewsBlur is open source under the MIT license and can be self-hosted with Docker Compose, "
                    "by running make or docker compose up. The GitHub repository at github.com/samuelclay/NewsBlur "
                    "has the instructions."
                ),
            ),
            (
                _("What makes Premium Pro worth $29 a month?"),
                _(
                    "Every feed in your account, up to 10,000 sites, is fetched every 5 to 15 minutes. Premium Pro "
                    "also includes 10 hours a week of Listen, 1,000 credits a month for natural language classifiers "
                    "and X feeds, regex classifiers on titles, authors, story text and URLs, self-serve OAuth "
                    "application registration and priority support."
                ),
            ),
            (
                _("Which NewsBlur plan should I choose?"),
                _(
                    "Start with how many sites you follow and the features you want. Free follows 64 sites. Premium "
                    "follows 1,024 and adds River of News, search and Text view. Premium Archive follows 4,096 and "
                    "adds the story archive, Ask AI, Daily Briefing, Listen and Web Feeds. Premium Pro follows "
                    "10,000 and fetches every one of them every 5 to 15 minutes."
                ),
            ),
            (
                _("How do I cancel my NewsBlur subscription?"),
                _(
                    "Open Manage, then Account, and change or cancel your plan there, or in the Apple App Store or "
                    "Google Play if you subscribed in an app. If you cancel, your account returns to the free plan "
                    "and your feeds and saved stories are never deleted."
                ),
            ),
        ),
    },
    "pricing-premium": {
        "title": _("NewsBlur Premium: 1,024 Sites, Search and River of News"),
        "description": _(
            "NewsBlur Premium is $36 a year: 1,024 sites updated up to 5x more often, full-text search, River of "
            "News, Text view, saved story tags and 10 credits a month."
        ),
        "image": "features/speed.png",
        "faq": (
            (
                _("How long is the free trial?"),
                _(
                    "30 days, with no credit card required. You get every NewsBlur Premium feature during the "
                    "trial."
                ),
            ),
            (
                _("Can I upgrade to Archive or Pro later?"),
                _(
                    "Yes, you can upgrade at any time. The rest of your Premium subscription is prorated "
                    "automatically."
                ),
            ),
            (
                _("How do the 10 monthly usage credits work?"),
                _(
                    "Premium includes 10 credits a month, spent first on natural language classifiers and X feeds. "
                    "A credit is 1 cent and covers 50 stories through a text classifier or 10 stories through an "
                    "image classifier. An X post costs 1 credit, 2 with photos or video and 1 more for a quoted "
                    "post, and profile lookups and empty checks are free. Usage billing keeps your classifiers and "
                    "X feeds running past your credits at 1 cent a credit (100 credits is $1), with an optional "
                    "monthly spending limit."
                ),
            ),
            (
                _("What payment methods do you accept?"),
                _(
                    "Credit and debit cards through Stripe, PayPal, Apple App Store in-app purchases and Google "
                    "Play."
                ),
            ),
            (
                _("Does NewsBlur Premium include search?"),
                _(
                    "Yes. Premium searches your stories by keyword or phrase in one site, a folder or everything "
                    "you follow, and searches your saved stories and tags. On Premium, search covers your recent "
                    "stories. Premium Archive and Premium Pro keep every story, so search reaches all of them."
                ),
            ),
            (
                _("What is the difference between NewsBlur Free and Premium?"),
                _(
                    "Free follows 64 sites. Premium follows 1,024 for $36 a year, checks them up to 5 times more "
                    "often and adds River of News, search, saved story tags with their own RSS feeds, Text view, "
                    "related sites, notifications, a private blurblog, URL classifiers, natural language classifiers "
                    "with 10 credits a month and 24 custom app icons."
                ),
            ),
        ),
    },
    "pricing-archive": {
        "title": _("NewsBlur Premium Archive: Keep Every Story Forever, $99/yr"),
        "description": _(
            "Premium Archive is $99 a year: 4,096 sites, every story archived forever, Ask AI, Daily Briefing, "
            "Listen, Web Feeds, MCP and CLI, and 100 credits a month."
        ),
        "image": "features/archive.png",
        "faq": (
            (
                _("Does Premium Archive include everything in Premium?"),
                _(
                    "Yes. Premium Archive includes every Premium feature plus 4,096 sites, permanent story archiving "
                    "and back-fill, Ask AI (100 questions a day), Daily Briefing, Listen (1 hour a month), Web "
                    "Feeds, Describe Feeds, Reorganize with AI, Story Clustering across all your feeds, full text, "
                    "folder and global training, the MCP server and CLI, and 100 credits a month."
                ),
            ),
            (
                _("Need more than 1 hour of Listen per month? What is Premium Archive Extra?"),
                _(
                    "Premium Archive Extra is $159 a year and includes every Premium Archive feature plus 10 hours "
                    "a month of Listen. If you listen even more, Premium Pro ($29 a month) includes 10 hours a week."
                ),
            ),
            (
                _("How far back does the archive go?"),
                _(
                    "When you subscribe to a site, NewsBlur back-fills as much of its history as the site makes "
                    "available. From then on every story is kept and searchable forever, and you can set "
                    "auto-mark-read timers for each site or folder from 1 to 365 days or Never."
                ),
            ),
            (
                _("What happens if I downgrade from Premium Archive?"),
                _(
                    "Your feeds and saved stories are never deleted. Your unread window returns to 30 days on "
                    "Premium or 14 days on Free, date range filtering and permanent back-fill pause, and stories "
                    "already archived remain available if you upgrade again."
                ),
            ),
            (
                _("Can I use Ask AI on any story?"),
                _(
                    "Yes. Premium Archive includes up to 100 Ask AI questions a day, with Claude Sonnet 5.5, GPT-6 "
                    "Luna, Gemini 3.8 Flash and Grok 4.7, on any story in your feeds, including archived stories."
                ),
            ),
            (
                _("Which NewsBlur plan has Ask AI?"),
                _(
                    "Every plan can try Ask AI. Free and Premium include 1 question a week, and Premium Archive and "
                    "Premium Pro include up to 100 questions a day."
                ),
            ),
            (
                _("Which NewsBlur plan has Web Feeds?"),
                _(
                    "Web Feeds, which follow any website even without an RSS feed, are part of Premium Archive and "
                    "Premium Pro."
                ),
            ),
            (
                _("Does NewsBlur keep every story forever?"),
                _(
                    "On Premium Archive and Premium Pro, yes. Every story from every site you follow is archived and "
                    "searchable forever, and stories can stay unread as long as you like. On Free and Premium, "
                    "stories stay unread for 14 and 30 days."
                ),
            ),
        ),
    },
    "pricing-pro": {
        "title": _("NewsBlur Premium Pro: 10,000 Sites, 5 to 15 Minute Fetching"),
        "description": _(
            "Premium Pro is $29 a month: 10,000 sites fetched every 5 to 15 minutes, regex training, 10 hours of "
            "Listen a week, 1,000 credits a month and OAuth apps."
        ),
        "image": "features/speed.png",
        "faq": (
            (
                _("Does Pro include everything in Archive?"),
                _(
                    "Yes. Premium Pro includes every Premium and Premium Archive feature plus up to 10,000 sites, "
                    "5 to 15 minute fetching for every feed, 10 hours a week of Listen, 1,000 credits a month, regex "
                    "classifiers (title, author, text and URL), self-serve OAuth application registration and "
                    "priority support."
                ),
            ),
            (
                _("Why is Pro monthly instead of yearly?"),
                _(
                    "Pro's fetching, 10 hours a week of Listen and 1,000 credits a month carry ongoing operating "
                    "costs, so Pro is billed monthly at $29 a month."
                ),
            ),
            (
                _("What does 5 to 15 minute fetching mean?"),
                _(
                    "Every feed in your account is checked at least every 15 minutes, with most feeds checked every "
                    "5 minutes, however often the feed publishes."
                ),
            ),
            (
                _("Do users connecting to my OAuth app need Premium Pro?"),
                _(
                    "No. Only registering and managing OAuth applications requires Premium Pro. People connecting "
                    "their NewsBlur accounts to your OAuth app can be on any plan, including Free."
                ),
            ),
            (
                _("Can I downgrade from Pro?"),
                _(
                    "Yes, you can switch to Premium Archive, Premium or Free at any time. Your feeds and saved "
                    "stories are never deleted."
                ),
            ),
            (
                _("What is the difference between Premium Pro and Premium Archive?"),
                _(
                    "Premium Archive is $99 a year for 4,096 sites. Premium Pro is $29 a month and adds 10,000 "
                    "sites, every feed fetched every 5 to 15 minutes, regex training, 10 hours a week of Listen in "
                    "place of 1 hour a month, 1,000 credits a month in place of 100, OAuth application registration "
                    "and priority support."
                ),
            ),
            (
                _("Can I filter RSS feeds with regular expressions?"),
                _(
                    "Yes, on Premium Pro. Regex classifiers match titles, authors, story text and URLs, and each "
                    "pattern can focus or hide the stories it matches."
                ),
            ),
            (
                _("Can NewsBlur handle 10,000 feeds?"),
                _(
                    "Yes. Premium Pro follows up to 10,000 sites and fetches every one of them every 5 to 15 "
                    "minutes."
                ),
            ),
        ),
    },
    "alt-feedly": {
        "title": _("Feedly Alternative: NewsBlur vs Feedly Compared | NewsBlur"),
        "description": _(
            "NewsBlur vs Feedly: training you control, Premium at $36 a year against $72 for Feedly Pro, open "
            "source and a native Mac app. Bring your Feedly OPML file."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("What is the best Feedly alternative?"),
                _(
                    "That depends on what you want from a reader. If you want to decide for yourself what to "
                    "read, with native apps for iPhone, iPad, Mac and Android, Listen, a choice of AI models and "
                    "open source code, NewsBlur does all of that for half the price of Feedly Pro: $36 a year "
                    "against $72."
                ),
            ),
            (
                _("Is NewsBlur cheaper than Feedly?"),
                _(
                    "Yes. Premium is $36 a year for 1,024 sites, half the price of Feedly Pro at $72, and Premium "
                    "Archive is $99 a year against $144 for Feedly Pro+. Premium Pro is $29 a month for 10,000 "
                    "sites, each fetched every 5 to 15 minutes."
                ),
            ),
            (
                _("Is there a free Feedly alternative?"),
                _(
                    "NewsBlur's free plan follows up to 64 sites on the web, Mobile Web, iOS, Mac and Android, "
                    "with training by author, tag, title and site. Every new account also starts with a 30 day "
                    "Premium trial, with no credit card needed."
                ),
            ),
            (
                _("How do I move my feeds from Feedly to NewsBlur?"),
                _(
                    "In Feedly, open Settings, then Organize Sources, and click Export OPML. In NewsBlur, open the "
                    "Manage menu, choose Import or upload sites and click Upload OPML File. Your sites and folders "
                    "come over, and NewsBlur emails you when the import is done."
                ),
            ),
            (
                _("How is NewsBlur's intelligence training different from Feedly AI?"),
                _(
                    "NewsBlur puts you in control: you Like, Dislike or Hide authors, tags, titles and sites, and on "
                    "paid plans URLs, full text, natural language text and image classifiers and regular "
                    "expressions. The rule that matched is highlighted in each story, so you always know why it "
                    "is shown or hidden. Feedly emphasizes algorithmic topic prioritization."
                ),
            ),
            (
                _("Is there a Feedly alternative with AI?"),
                _(
                    "NewsBlur's Ask AI answers questions about any story with Claude, GPT, Gemini or Grok, up to "
                    "100 a day on Premium Archive and Premium Pro, and Daily Briefing writes up your top stories on "
                    "a schedule. NewsBlur doesn't use your reading or your questions to train models."
                ),
            ),
            (
                _("What does NewsBlur Premium Pro offer compared to Feedly?"),
                _(
                    "Premium Pro is $29 a month. It follows up to 10,000 sites and fetches every one of them every "
                    "5 to 15 minutes, with 10 hours of Listen a week, 1,000 credits a month for natural language "
                    "classifiers and X feeds, regex classifiers, OAuth applications and priority support. Feedly's "
                    "Enterprise plan follows 2,500 sources."
                ),
            ),
            (
                _("Is Feedly open source?"),
                _(
                    "No. Feedly is proprietary and closed source. NewsBlur is open source under the MIT license, "
                    "and you can use it at newsblur.com or run your own copy with Docker Compose."
                ),
            ),
        ),
    },
    "alt-inoreader": {
        "title": _("Inoreader Alternative: NewsBlur vs Inoreader | NewsBlur"),
        "description": _(
            "NewsBlur vs Inoreader: visual training beside regex rules, four AI models to choose from, open "
            "source and a native Mac app. Bring your Inoreader OPML file."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("How do I move my feeds from Inoreader to NewsBlur?"),
                _(
                    "In Inoreader, open Preferences, then Import/Export, and click Export Subscriptions to download "
                    "your OPML file. In NewsBlur, open the Manage menu, choose Import or upload sites and click "
                    "Upload OPML File. Your sites and folders come over, and NewsBlur emails you when the import "
                    "is done."
                ),
            ),
            (
                _("Why switch from Inoreader to NewsBlur?"),
                _(
                    "NewsBlur combines visual intelligence training with natural language text and image "
                    "classifiers, a choice of AI models in Ask AI, Listen and podcasts, Describe Feeds, Reorganize "
                    "with AI, an MCP server with 28 tools and a CLI. It has its own apps for iPhone, iPad, Mac and "
                    "Android plus Mobile Web, and all of it is open source under the MIT license."
                ),
            ),
            (
                _("How do NewsBlur and Inoreader compare on price?"),
                _(
                    "NewsBlur's free plan follows 64 sites and every new account starts with a 30 day Premium "
                    "trial, while Inoreader's free plan follows 150 sources. Premium is $36 a year for 1,024 sites "
                    "against $30 a year for 500 sources on Inoreader Supporter, Premium Archive is $99 a year for "
                    "4,096 sites, and Premium Pro is $29 a month for 10,000 sites."
                ),
            ),
            (
                _("How does Premium Archive compare with Inoreader Pro?"),
                _(
                    "Premium Archive is $99 a year, slightly less than Inoreader Pro at $99.99. It keeps every "
                    "story forever with back-fill and includes Ask AI with a choice of models, Daily Briefing, an "
                    "hour of Listen a month, Web Feeds, Describe Feeds, Reorganize with AI, the MCP server and CLI, "
                    "and 100 credits a month. For more speed, Premium Pro fetches every one of up to 10,000 feeds "
                    "every 5 to 15 minutes."
                ),
            ),
            (
                _("Does NewsBlur support regex filters and web feeds like Inoreader?"),
                _(
                    "Yes. Premium Pro has regex classifiers that match story titles, authors, text and URLs, beside "
                    "Like, Dislike and Hide and natural language classifiers. Premium Archive and Premium Pro "
                    "include Web Feeds, which typically find 3 to 5 story patterns on a site without RSS, and full "
                    "text, folder and global training."
                ),
            ),
            (
                _("How does NewsBlur's AI compare to Inoreader's AI?"),
                _(
                    "NewsBlur lets you choose Claude Sonnet 5.5, GPT-6 Luna, Gemini 3.8 Flash or Grok 4.7 for up "
                    "to 100 Ask AI questions a day, with natural language text and image classifiers, Daily "
                    "Briefing, Describe Feeds, Reorganize with AI and an MCP server with 28 tools. Inoreader offers "
                    "built-in AI summaries and topic monitoring from a single provider, without a choice of model "
                    "or an official MCP server."
                ),
            ),
            (
                _("Is Inoreader open source?"),
                _(
                    "No. Inoreader is closed source, with no native Mac app and no self-hosted option. NewsBlur is "
                    "open source under the MIT license, from the apps to every backend service, and you can run "
                    "your own copy with Docker Compose."
                ),
            ),
            (
                _("Is there a free Inoreader alternative?"),
                _(
                    "NewsBlur's free plan follows up to 64 sites, with training by author, tag, title and site, "
                    "Reddit feeds, email newsletters and the apps for iPhone, iPad, Mac and Android. New accounts "
                    "also get a 30 day Premium trial, with no credit card needed."
                ),
            ),
        ),
    },
    "alt-google-reader": {
        "title": _("Google Reader Alternative, Running Since 2009 | NewsBlur"),
        "description": _(
            "NewsBlur launched in 2009 and outlasted Google Reader. It keeps folders, the River of News, "
            "Google Reader keys and sharing, and imports your old subscriptions."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("What is the closest Google Reader replacement still being developed?"),
                _(
                    "NewsBlur launched in 2009, four years before Google Reader shut down, and has been developed "
                    "independently for over 17 years. It keeps Google Reader's chronological River of News, "
                    "folders, keyboard shortcuts and shared stories, and adds intelligence training, Listen and "
                    "podcasts, Ask AI, Daily Briefing, Web Feeds, Story Clustering and native apps for iPhone, "
                    "iPad, Mac and Android."
                ),
            ),
            (
                _("Can I still import an old Google Reader Takeout OPML file?"),
                _(
                    "Yes. In NewsBlur, open the Manage menu, choose Import or upload sites and click Upload OPML "
                    "File, then pick your subscriptions.xml or .opml file. NewsBlur imports your folders and feeds "
                    "and skips dead sites."
                ),
            ),
            (
                _("Why won't NewsBlur disappear like Google Reader did?"),
                _(
                    "NewsBlur is an independent business paid for by its readers, running continuously since 2009, "
                    "and it is open source under the MIT license. You can download your OPML file any time from "
                    "Account or Preferences, or run your own copy with Docker Compose."
                ),
            ),
            (
                _("Is NewsBlur free like Google Reader?"),
                _(
                    "NewsBlur has a free plan for up to 64 sites, and every new account starts with a 30 day "
                    "Premium trial. Paid plans are Premium at $36 a year for 1,024 sites, Premium Archive at $99 a "
                    "year for 4,096 sites and Premium Pro at $29 a month for 10,000 sites."
                ),
            ),
            (
                _("Can I use Google Reader's keyboard shortcuts in NewsBlur?"),
                _(
                    "Yes. Press ? on the web and pick the Google Reader preset, which brings back g then a for "
                    "everything, g then s for saved stories, g then h for the dashboard and u for the sidebar. "
                    "Changing keys and presets is part of Premium, Premium Archive and Premium Pro."
                ),
            ),
            (
                _("Does NewsBlur have Google Reader's River of News and sharing?"),
                _(
                    "Yes. The River of News reads a whole folder as one stream on Premium and up. Shared stories "
                    "go on your blurblog, a public page with comments that friends can follow on every plan, and "
                    "Premium can make it private."
                ),
            ),
        ),
    },
    "compare-feedbin": {
        "title": _("Feedbin Alternative: NewsBlur vs Feedbin Compared | NewsBlur"),
        "description": _(
            "NewsBlur vs Feedbin: both are open source, and NewsBlur adds training, Listen, its own apps and a "
            "free plan. Premium is $36 a year against $50 for Feedbin."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("How do NewsBlur and Feedbin compare on price?"),
                _(
                    "NewsBlur has a free plan for 64 sites and a 30 day Premium trial, and its paid plans are "
                    "Premium at $36 a year for 1,024 sites, Premium Archive at $99 a year for 4,096 sites and "
                    "Premium Pro at $29 a month for 10,000 sites. Feedbin has no free plan and charges $50 a year "
                    "for a single plan."
                ),
            ),
            (
                _("Does NewsBlur support podcast playback like Feedbin?"),
                _(
                    "Yes. NewsBlur plays podcasts on every plan, in the same player as Listen, which reads your "
                    "stories aloud on the web, Mobile Web, iPhone, iPad, Mac and Android with voice rotation and "
                    "over your music."
                ),
            ),
            (
                _("Does NewsBlur have official native apps while Feedbin relies on third-party apps?"),
                _(
                    "Yes. NewsBlur builds its own apps for iPhone, iPad, Mac and Android plus Mobile Web, and also "
                    "syncs with Reeder, NetNewsWire, Unread and ReadKit. Feedbin relies on third-party apps for "
                    "native mobile and desktop reading."
                ),
            ),
            (
                _("How do I move my feeds from Feedbin to NewsBlur?"),
                _(
                    "Export your OPML file from Feedbin's Import & Export settings. In NewsBlur, open the Manage "
                    "menu, choose Import or upload sites and click Upload OPML File. Your sites and folders come "
                    "over, and NewsBlur emails you when the import is done."
                ),
            ),
            (
                _("Is Feedbin open source like NewsBlur?"),
                _(
                    "Yes, both are open source under the MIT license. Self-hosting Feedbin is possible but "
                    "unsupported, while NewsBlur documents a Docker Compose install of the whole service."
                ),
            ),
            (
                _("Can I keep using Reeder or NetNewsWire with NewsBlur?"),
                _(
                    "Yes. Reeder, NetNewsWire, ReadKit, Unread and other apps sync with your NewsBlur account on "
                    "every plan, including Free. Add your NewsBlur account in the app and your sites, folders and "
                    "read stories stay in step with NewsBlur's own apps."
                ),
            ),
        ),
    },
    "compare-the-old-reader": {
        "title": _("NewsBlur vs The Old Reader: Features and Prices | NewsBlur"),
        "description": _(
            "NewsBlur vs The Old Reader: training, Story Clustering, Listen, AI and its own apps for iPhone, "
            "iPad, Mac and Android, all open source. Bring your feeds over."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("How do NewsBlur and The Old Reader compare?"),
                _(
                    "The Old Reader stays focused on a simple Google Reader style reader on the web. NewsBlur keeps "
                    "that fast, chronological reading and adds intelligence training, natural language "
                    "classifiers, Story Clustering, Ask AI, Daily Briefing, Listen and podcasts, Web Feeds, "
                    "Describe Feeds, Reorganize with AI, an MCP server and CLI, and its own apps for iPhone, iPad, "
                    "Mac and Android."
                ),
            ),
            (
                _("Does The Old Reader have official mobile or Mac apps?"),
                _(
                    "No. The Old Reader has no official native apps and limited third-party support. NewsBlur has "
                    "its own apps for iPhone, iPad, Mac and Android plus Mobile Web, and syncs with Reeder, "
                    "NetNewsWire, Unread and ReadKit."
                ),
            ),
            (
                _("How do NewsBlur and The Old Reader compare on pricing?"),
                _(
                    "NewsBlur has a free plan for 64 sites and a 30 day Premium trial, then Premium at $36 a year "
                    "for 1,024 sites, Premium Archive at $99 a year for 4,096 sites and Premium Pro at $29 a month "
                    "for 10,000 sites. The Old Reader offers 100 free feeds and a $30 a year Premium plan."
                ),
            ),
            (
                _("How do I move from The Old Reader to NewsBlur?"),
                _(
                    "Export your OPML file from The Old Reader's settings. In NewsBlur, open the Manage menu, "
                    "choose Import or upload sites and click Upload OPML File. Your sites and folders come over, "
                    "and NewsBlur emails you when the import is done."
                ),
            ),
            (
                _("Can I follow friends and share stories on NewsBlur?"),
                _(
                    "Yes. Stories you share go on your blurblog, a public page with comments that friends can "
                    "follow, on every plan, and Premium can make it private. If you would rather read alone, turn "
                    "sharing off with Disable Social."
                ),
            ),
            (
                _("Is The Old Reader open source?"),
                _(
                    "No. The Old Reader is proprietary. NewsBlur is open source under the MIT license, from the "
                    "apps to every backend service, and you can run your own copy with Docker Compose."
                ),
            ),
        ),
    },
    "compare-readwise": {
        "title": _("Readwise Reader Alternative: NewsBlur vs Readwise | NewsBlur"),
        "description": _(
            "NewsBlur vs Readwise Reader: an RSS reader with training, Web Feeds and podcasts against a "
            "read-later app. $36 a year against $96, and how to use both."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("What is the main difference between NewsBlur and Readwise Reader?"),
                _(
                    "NewsBlur is an RSS reader built for following many sites, with intelligence training, natural "
                    "language classifiers, Story Clustering, Web Feeds, Listen and podcasts, and an MCP server and "
                    "CLI, and it is open source under the MIT license. Readwise Reader is a proprietary read-later "
                    "app centered on PDFs, EPUBs, deep highlighting and Readwise review."
                ),
            ),
            (
                _("How do NewsBlur Web Feeds differ from Readwise Reader's URL saving?"),
                _(
                    "Readwise Reader clips and saves web pages one at a time. NewsBlur's Web Feeds turn a site "
                    "without RSS into a subscription that keeps updating, after finding the repeating story "
                    "patterns on the page. Web Feeds are part of Premium Archive and Premium Pro."
                ),
            ),
            (
                _("How do NewsBlur and Readwise Reader compare on pricing?"),
                _(
                    "NewsBlur has a free plan for 64 sites and a 30 day Premium trial, then Premium at $36 a year, "
                    "Premium Archive at $99 a year and Premium Pro at $29 a month. Readwise Reader has no free plan "
                    "and costs $96 a year."
                ),
            ),
            (
                _("Can I use NewsBlur and Readwise together?"),
                _(
                    "Yes. Triage your feeds in NewsBlur with intelligence training, then send saved or focused "
                    "stories to Readwise with IFTTT or Zapier, which work on every plan. A saved story tag also has "
                    "its own RSS feed on Premium and up."
                ),
            ),
            (
                _("Does NewsBlur read PDFs and EPUBs?"),
                _(
                    "No. NewsBlur is built for feeds: RSS, Web Feeds, newsletters, Reddit, X, YouTube and podcasts. "
                    "If your reading is mostly PDFs and books, Readwise Reader handles those, and you can still "
                    "follow your sites in NewsBlur."
                ),
            ),
            (
                _("Is Readwise Reader open source?"),
                _(
                    "No. Readwise Reader is proprietary and works only in its own apps. NewsBlur is open source "
                    "under the MIT license, syncs with third-party apps like Reeder and NetNewsWire, and you can run "
                    "your own copy with Docker Compose."
                ),
            ),
        ),
    },
    "alt-open-source": {
        "title": _("Open Source RSS Readers: NewsBlur vs FreshRSS | NewsBlur"),
        "description": _(
            "NewsBlur is MIT licensed, from the web reader to its iPhone, iPad, Mac and Android apps. How it "
            "compares with FreshRSS, Miniflux and Tiny Tiny RSS."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("Is NewsBlur really 100% open source?"),
                _(
                    "Yes. NewsBlur is under the permissive MIT license on GitHub, covering the web reader, Mobile "
                    "Web, the iPhone, iPad, Mac and Android apps, the MCP server, the CLI and every backend "
                    "service."
                ),
            ),
            (
                _("Which open source RSS readers also offer an official hosted service?"),
                _(
                    "NewsBlur at newsblur.com and Miniflux at miniflux.app both offer an official hosted service "
                    "beside self-hosting. NewsBlur's hosted service has a free plan, and it pairs Docker "
                    "self-hosting with its own iPhone, iPad, Mac and Android apps, Listen and AI tools."
                ),
            ),
            (
                _(
                    "How do the open source licenses compare across NewsBlur, FreshRSS, Miniflux, and Tiny Tiny RSS?"
                ),
                _(
                    "NewsBlur uses the permissive MIT license, Miniflux uses Apache 2.0, Tiny Tiny RSS uses GPL-3.0 "
                    "and FreshRSS uses AGPL-3.0. All four let you inspect the source code and avoid proprietary "
                    "lock-in."
                ),
            ),
            (
                _("Do I have to run my own server to use an open source RSS reader?"),
                _(
                    "No. You can sign up for NewsBlur at newsblur.com, free for up to 64 sites with a 30 day "
                    "Premium trial, and still get the open source code, OPML export and the option to self-host "
                    "with Docker Compose whenever you like."
                ),
            ),
            (
                _("How can I contribute to NewsBlur?"),
                _(
                    "Clone the repository from GitHub and run make to start it locally with Docker Compose, then "
                    "follow the code style in AGENTS.md. Bring questions, suggestions and bugs to "
                    "forum.newsblur.com, and open a pull request on GitHub when your change is ready."
                ),
            ),
            (
                _("Are NewsBlur's iPhone, Mac and Android apps open source too?"),
                _(
                    "Yes. The native apps for iPhone, iPad, Mac and Android live in the same GitHub repository as "
                    "the web reader and backend, under the same MIT license."
                ),
            ),
        ),
    },
    "alt-self-hosted": {
        "title": _("Self-Hosted RSS Reader: Run NewsBlur with Docker | NewsBlur"),
        "description": _(
            "Run NewsBlur on your own server with Docker Compose: what you need, the install commands, settings, "
            "AI on your own keys, and how it compares with FreshRSS."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("How do I start a self-hosted NewsBlur instance with Docker?"),
                _(
                    "Clone https://github.com/samuelclay/NewsBlur and run make, or docker compose up, from the "
                    "repository root. Docker Compose starts the Django web app, Celery workers, Node.js services, "
                    "PostgreSQL, MongoDB, Redis, Elasticsearch, HAProxy and Nginx, and applies the migrations."
                ),
            ),
            (
                _(
                    "How do I fix 'the host 127.0.0.1:8000 does not belong to the domain example.com' when "
                    "self-hosting NewsBlur?"
                ),
                _(
                    "Django's Site record starts as example.com. Set DOMAIN and ALLOWED_HOSTS in "
                    "newsblur_web/local_settings.py to your hostname, or update the django_site row from "
                    "manage.py shell, then restart the web container."
                ),
            ),
            (
                _("How do AI features work on a self-hosted NewsBlur server?"),
                _(
                    "A self-hosted server has no credits or usage billing. Configure your own API keys and the "
                    "natural language text and image classifiers, Ask AI, Daily Briefing, Describe Feeds and "
                    "Reorganize with AI run straight against your provider, with no NewsBlur credit limit. "
                    "ASK_AI_MODELS and BRIEFING_MODELS can also point at your own model, such as Ollama or any "
                    "OpenAI-compatible server."
                ),
            ),
            (
                _("How much RAM does self-hosting NewsBlur require compared to FreshRSS or Miniflux?"),
                _(
                    "NewsBlur runs a full stack of Django, Celery, Node.js, PostgreSQL, MongoDB, Redis and "
                    "Elasticsearch, and needs 2 to 4 GB of RAM. Miniflux, a Go binary with PostgreSQL at about 128 "
                    "MB, and FreshRSS, PHP with SQLite at about 256 MB, are much lighter if you want a minimal "
                    "server."
                ),
            ),
            (
                _("How do I update a self-hosted NewsBlur?"),
                _(
                    "Run git pull in the repository, then make. make starts or updates the containers and applies "
                    "any new database migrations. make log shows the web and Node logs if something looks wrong."
                ),
            ),
            (
                _("Can I move between newsblur.com and my own server?"),
                _(
                    "Yes. Download OPML from your Account on newsblur.com and upload it to your server under "
                    "Manage, Import or upload sites, Upload OPML File. The same file takes you back to the hosted "
                    "service if you tire of server upkeep."
                ),
            ),
        ),
    },
    "ios-static": {
        "title": _("RSS Reader for iPhone and iPad, Free Download | NewsBlur"),
        "description": _(
            "NewsBlur is a free, native RSS reader for iPhone and iPad with offline reading, a widget, Listen and "
            "Ask AI, in sync with the web, Mac and Android."
        ),
        "image": "features/ios-ipad-magazine.png",
        "faq": (
            (
                _("Is the NewsBlur iPhone app free?"),
                _(
                    "Yes. NewsBlur is free to download from the App Store for iPhone and iPad, and a free account "
                    "follows up to 64 sites. Every new account starts with a 30 day Premium trial with no credit "
                    "card, and your plan comes with you to every device."
                ),
            ),
            (
                _("Does NewsBlur have an iPhone widget?"),
                _(
                    "Yes. Add the NewsBlur widget to your home screen to see three to six of your stories without "
                    "opening the app."
                ),
            ),
            (
                _("Does the NewsBlur iPhone app sync with the web?"),
                _(
                    "Yes. Sign in with the same account on iPhone, iPad, the web, Mac and Android, and your sites, "
                    "folders, training, read stories and saved stories stay in sync. What you read or save offline "
                    "syncs when you reconnect."
                ),
            ),
            (
                _("Can I read RSS feeds offline on my iPhone?"),
                _(
                    "Yes. NewsBlur downloads stories, article text and images in the background. It keeps them "
                    "within the Stories to store limit you set, and Delete offline stories in Preferences gives the "
                    "space back."
                ),
            ),
            (
                _("What does NewsBlur look like on iPad?"),
                _(
                    "On iPad your feeds, stories and the open story sit side by side in three columns, and you can "
                    "drag the divider to resize them. The story list can be a List, a Magazine or a Grid."
                ),
            ),
            (
                _("Can I use another RSS app on iPhone with my NewsBlur account?"),
                _(
                    "Yes. Reeder, NetNewsWire, ReadKit, Unread, lire and Fiery Feeds sync with your NewsBlur account "
                    "through its open API, on every plan including Free."
                ),
            ),
            (
                _("Is the NewsBlur iOS app open source?"),
                _(
                    "Yes. The iPhone, iPad and Mac app is open source under the MIT license, in the same GitHub "
                    "repository as the rest of NewsBlur."
                ),
            ),
        ),
    },
    "mac-static": {
        "title": _("RSS Reader for Mac with Widgets and Notifications | NewsBlur"),
        "description": _(
            "NewsBlur for Mac is a free, native RSS reader with desktop and Notification Center widgets, "
            "notifications for the sites you pick and full keyboard control."
        ),
        "image": "features/macos-widgets.jpg",
        "faq": (
            (
                _("Is there a free RSS reader for Mac?"),
                _(
                    "Yes. NewsBlur for Mac is free on the Mac App Store, and a free account follows up to 64 sites. "
                    "Every new account starts with a 30 day Premium trial with no credit card."
                ),
            ),
            (
                _("Does NewsBlur have a Mac widget?"),
                _(
                    "Yes. Add NewsBlur widgets to Notification Center or your desktop and give each one its own "
                    "folder or site. Medium widgets show three stories and large widgets show six, and stories you "
                    "trained away stay out."
                ),
            ),
            (
                _("How do I add a NewsBlur widget on my Mac?"),
                _(
                    "Click the date and time in the menu bar, click Edit Widgets, search for NewsBlur and pick a "
                    "size. Then right click the widget, choose Edit Widget and pick a folder or site."
                ),
            ),
            (
                _("Can NewsBlur send Mac notifications for new stories?"),
                _(
                    "Yes. Open a site, choose Site, Notifications from the menu bar, pick every unread story or only "
                    "Focus stories and turn on iOS, which covers the Mac app too. Notifications are on Premium and "
                    "up, and per-classifier notifications are on Premium Archive and Premium Pro."
                ),
            ),
            (
                _("What keyboard shortcuts does NewsBlur for Mac have?"),
                _(
                    "Space and Shift Space page through a story and move on to the next or previous unread one, n "
                    "and p open the next or previous unread story, and y starts Listen. Command W hides the window "
                    "while NewsBlur keeps running, and Command Shift N opens your notification settings."
                ),
            ),
            (
                _("Does NewsBlur for Mac sync with my iPhone?"),
                _(
                    "Yes. Your read stories, saved stories and training sync between the Mac, iPhone, iPad, Android "
                    "and the web, and new stories stream in as they're published."
                ),
            ),
            (
                _("Is NewsBlur for Mac open source?"),
                _(
                    "Yes. NewsBlur for Mac is open source under the MIT license, in the same GitHub repository as the "
                    "iPhone, iPad and Android apps and the web reader."
                ),
            ),
        ),
    },
    "android-static": {
        "title": _("RSS Reader App for Android, Free with Widgets | NewsBlur"),
        "description": _(
            "NewsBlur for Android is a free, native RSS reader with home screen widgets, a tablet and foldable "
            "layout, offline reading, Listen and Ask AI, synced everywhere."
        ),
        "image": "features/android-tablet.png",
        "faq": (
            (
                _("Is the NewsBlur Android app free?"),
                _(
                    "Yes. NewsBlur is free on Google Play, and a free account follows up to 64 sites. Every new "
                    "account starts with a 30 day Premium trial with no credit card, and you can subscribe to "
                    "Premium Archive or Premium Pro right in the app."
                ),
            ),
            (
                _("Does NewsBlur have an Android widget?"),
                _(
                    "Yes. The NewsBlur home screen widget shows headlines from the sites you choose in Widget Sites, "
                    "on a Default card or a Transparent background. It refreshes in the background, and tapping a "
                    "headline opens the story."
                ),
            ),
            (
                _("Can I read RSS feeds offline on Android?"),
                _(
                    "Yes. NewsBlur for Android loads your feeds and stories from its local cache, so they show up "
                    "right away even with no connection, and it syncs in the background."
                ),
            ),
            (
                _("Does NewsBlur work on Android tablets and foldables?"),
                _(
                    "Yes. On a tablet or an unfolded foldable, the story list and the story you're reading sit side "
                    "by side in portrait and landscape, and your feeds slide in over them when you need them."
                ),
            ),
            (
                _("Does NewsBlur have a black theme for OLED screens?"),
                _(
                    "Yes. The Black theme uses true black backgrounds, made for OLED screens. You can also read in "
                    "Light, Warm or Gray, or leave the theme on Auto to follow your phone."
                ),
            ),
            (
                _("Does the Android app sync with NewsBlur on the web and iPhone?"),
                _(
                    "Yes. Sign in with the same account and your sites, folders, training, read stories and saved "
                    "stories stay in sync between Android, the web, iPhone, iPad and Mac."
                ),
            ),
            (
                _("Is the NewsBlur Android app open source?"),
                _(
                    "Yes. The Android app is open source under the MIT license, in the same GitHub repository as the "
                    "rest of NewsBlur."
                ),
            ),
        ),
    },
    "about": {
        "title": _("About NewsBlur: An Independent News Reader Since 2009"),
        "description": _(
            "NewsBlur is an independent, open source personal news reader built by Samuel Clay since 2009. Meet "
            "the team, read the story so far and see what it's built with."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("Who makes NewsBlur?"),
                _(
                    "Samuel Clay founded NewsBlur and still builds and runs it independently, in San Francisco and "
                    "Western Massachusetts. Lyric, a dog, is the Chief Morale Officer."
                ),
            ),
            (
                _("When did NewsBlur start?"),
                _(
                    "Samuel built the first version in 2009, almost entirely underground on the A train in New York "
                    "City. NewsBlur launched to the public in 2010, and Premium accounts followed that October."
                ),
            ),
            (
                _("Is NewsBlur open source?"),
                _(
                    "Yes. The server, the web reader and the iPhone, iPad, Mac and Android apps are all open source "
                    "under the MIT license on GitHub, and you can run your own copy with Docker."
                ),
            ),
            (
                _("How is NewsBlur paid for?"),
                _(
                    "Readers pay for it, and there are no ads. A free account follows up to 64 sites, and Premium "
                    "($36 a year), Premium Archive ($99 a year) and Premium Pro ($29 a month) pay for the servers."
                ),
            ),
            (
                _("Is NewsBlur still being developed?"),
                _(
                    "Yes. NewsBlur 17 came out for iPhone, iPad, Mac and Android in November 2026, and the web "
                    "reader keeps adding features, like restyling feeds and stories and custom keyboard shortcuts in "
                    "December 2026."
                ),
            ),
            (
                _("What is NewsBlur built with?"),
                _(
                    "The server runs on Django, Celery, Elasticsearch, MongoDB, PostgreSQL, Redis and Node.js. The "
                    "web reader uses jQuery, Backbone.js and Underscore.js, the iPhone, iPad and Mac apps are written "
                    "in Swift and Objective-C, and the Android app in Kotlin."
                ),
            ),
        ),
    },
    "press": {
        "title": _("NewsBlur Press Kit: Logos, Screenshots and Coverage"),
        "description": _(
            "Download official NewsBlur logos and 2026 screenshots, read fast facts and the boilerplate, reach "
            "the founder for interviews and browse selected coverage."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("Where can I download the NewsBlur logo?"),
                _(
                    "The press kit links the app icon and badge and the sun mark as SVG files, a 512 by 512 PNG, "
                    "64 and 16 pixel favicons, and wordmarks for light and dark backgrounds."
                ),
            ),
            (
                _("Where can I find NewsBlur screenshots?"),
                _(
                    "The press kit has 2026 screenshots of the web reader's four themes, Listen, Ask AI, the Daily "
                    "Briefing, the iPad app, the Mac widgets and the Android app. Click a screenshot to open the full "
                    "size file."
                ),
            ),
            (
                _("Who do I contact for an interview about NewsBlur?"),
                _(
                    "Contact Samuel Clay, NewsBlur's founder, directly for interviews, podcasts, product demos and "
                    "commentary on RSS, personal news readers and the open web. Samuel's contact details are at the "
                    "top of the press kit."
                ),
            ),
            (
                _("Can I get a NewsBlur review account?"),
                _("Yes. Ask Samuel Clay through the press contact at the top of the press kit."),
            ),
            (
                _("When was NewsBlur founded?"),
                _(
                    "Samuel Clay founded NewsBlur in 2009. It launched to the public in 2010 and went through Y "
                    "Combinator in 2012."
                ),
            ),
            (
                _("How does NewsBlur make money?"),
                _(
                    "Readers pay for it, and there are no ads. Free accounts follow up to 64 sites, and Premium is $36 "
                    "a year, Premium Archive $99 a year and Premium Pro $29 a month."
                ),
            ),
        ),
    },
    "contact": {
        "title": _("Contact NewsBlur: Support by Email and Forum"),
        "description": _(
            "Contact NewsBlur support by email with questions about NewsBlur or your account, reach the Android "
            "team, or ask on the NewsBlur support forum."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("How do I contact NewsBlur support?"),
                _(
                    "Email general support from this page with questions about NewsBlur or your account. Samuel "
                    "Clay, NewsBlur's developer, answers it. You can also ask on the NewsBlur support forum."
                ),
            ),
            (
                _("How do I get help with the NewsBlur Android app?"),
                _("Email the Android support address on this page to reach the NewsBlur Android team."),
            ),
            (
                _("Where is the NewsBlur support forum?"),
                _(
                    "The NewsBlur support forum is at forum.newsblur.com. Ask questions, report problems or suggest "
                    "features there."
                ),
            ),
            (
                _("Where can I report a bug in NewsBlur?"),
                _(
                    "Report it on the support forum or by email from this page. NewsBlur is open source, so you can "
                    "also open an issue on GitHub."
                ),
            ),
            (
                _("Who runs NewsBlur?"),
                _("NewsBlur is developed by Samuel Clay at NewsBlur, Inc."),
            ),
            (
                _("How can journalists contact NewsBlur?"),
                _(
                    "The press kit has the founder's press contact, along with logos, screenshots and fast facts."
                ),
            ),
        ),
    },
}
