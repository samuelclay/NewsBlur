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
}
