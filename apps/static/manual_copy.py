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
                    "Paste the subreddit's address, like https://www.reddit.com/r/programming, into Add "
                    "Site, the + at the bottom of the sidebar. It works on every plan, including Free, as do "
                    "user profiles, multireddits, comment threads and Reddit searches."
                ),
            ),
            (
                _("Why did my Reddit RSS feed stop working?"),
                _(
                    "Reddit began refusing feed requests in October 2026 with 403 and 429 errors and "
                    '"You\'ve been blocked by network security" pages. Since November 10, NewsBlur gets '
                    "Reddit posts from RedListen, so subreddit, user and search feeds update again with "
                    "nothing to change on your side."
                ),
            ),
            (
                _("Can I follow r/all or the Reddit front page?"),
                _(
                    "No. Reddit's front page, r/all and r/popular aren't available, and those feeds say so. "
                    "Hot and Top read the same as New."
                ),
            ),
            (
                _("Can I follow X (Twitter) accounts in an RSS reader?"),
                _(
                    "Yes, any public X profile, on any plan including Free. Turn on usage billing in "
                    "Account, Usage credits on the web, then paste an x.com or twitter.com address into Add "
                    "Site."
                ),
            ),
            (
                _("How much do X feeds cost?"),
                _(
                    "Each X post costs 1 credit, or 1 cent, so 100 credits is $1. Photos or video make it 2, "
                    "a quoted post adds 1, and profile lookups and empty checks are free. Paid plans use "
                    "their monthly credits first: 10 on Premium, 100 on Premium Archive, 1,000 on Premium "
                    "Pro."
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
                    "Every NewsBlur account has a unique @newsletters.newsblur.com email address. Subscribe "
                    "or forward newsletters to it and each sender appears as its own feed beside your RSS "
                    "feeds."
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
                    "Yes. Subscribe on Substack with your @newsletters.newsblur.com address and new issues "
                    "arrive as stories in their own feed. Beehiiv, Ghost, Buttondown and any other email "
                    "newsletter work the same way."
                ),
            ),
            (
                _("How do I forward newsletters from Gmail to NewsBlur?"),
                _(
                    "Set up a Gmail auto-forwarding rule that sends your newsletters to your "
                    "@newsletters.newsblur.com address. Each sender then shows up as its own feed."
                ),
            ),
            (
                _("Do I need a separate newsletter to RSS service?"),
                _(
                    "No. Every NewsBlur account, including Free, has its own newsletter address, and "
                    "newsletters sent to it appear as feeds."
                ),
            ),
            (
                _("Can I train and search my newsletters?"),
                _(
                    "Yes. Each sender is its own feed, so intelligence training, folders, saved stories, "
                    "search and Listen all work on newsletters as on RSS feeds. Search needs Premium, and "
                    "Listen beyond 60-second previews needs Premium Archive or Premium Pro."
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
                    "Open Add + Discover Sites from the + at the bottom of the sidebar and search for the "
                    "topic. It covers every feed type, so cooking returns blogs, YouTube channels, "
                    "subreddits and podcasts. Or browse the Popular tab by category."
                ),
            ),
            (
                _("Does NewsBlur have an RSS feed directory?"),
                _(
                    "Yes. Add + Discover Sites holds over 63,000 verified, categorized feeds: 14,000 RSS "
                    "feeds, 32,000 podcasts, 7,300 newsletters, 6,600 subreddits and 2,000 YouTube channels. "
                    "Browsing is free on every plan."
                ),
            ),
            (
                _("How do I find sites similar to one I already read?"),
                _(
                    "Click Related sites at the top of any feed or folder for a scrolling list of related "
                    "sites, each with its five latest stories to try or add. Related sites are part of "
                    "Premium."
                ),
            ),
            (
                _("How does Describe find feeds from a description?"),
                _(
                    "An AI model turns your sentence into search phrases, runs them against NewsBlur's feed "
                    "index, judges each candidate's recent headlines against what you wrote, then searches "
                    "the open web for sites NewsBlur hasn't seen. Each feed is marked Strong, Good or Weak "
                    "match, with a reason."
                ),
            ),
            (
                _("Can I find YouTube channels and podcasts as feeds?"),
                _(
                    "Yes. The YouTube tab has over 2,000 verified channels and the Podcasts tab 32,000 "
                    "podcasts, by category and genre. Click Try to preview the latest videos or episodes, "
                    "then subscribe."
                ),
            ),
            (
                _("What plan do I need for Describe?"),
                _(
                    "Describe is part of Premium Archive ($99 a year) and Premium Pro ($29 a month). "
                    "Browsing is free on every plan, and related sites come with Premium."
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
                    "Open a story, click Train this story or press t, and Dislike or Hide a word in the "
                    "title. Matching stories stay hidden. In Manage Training you can add a keyword before "
                    "any story has it."
                ),
            ),
            (
                _("Can I hide stories by keyword across all my feeds?"),
                _(
                    "Yes, with Premium Archive or Premium Pro: set a rule to all sites or to one folder. On "
                    "Free and Premium, each rule covers one site."
                ),
            ),
            (
                _("What is the difference between Like, Dislike and Hide?"),
                _(
                    "Like turns matching stories green and shows them in Focus. Dislike hides them unless a "
                    "like also matches. Hide keeps a story hidden even when a like matches."
                ),
            ),
            (
                _("How do natural language text and image classifiers work?"),
                _(
                    "You describe a topic, or what a story's photos should show, and AI checks each new story "
                    "against it. One credit, 1 cent, covers 50 stories through a text classifier or 10 "
                    "through an image classifier. Premium includes 10 credits a month, Premium Archive 100 "
                    "and Premium Pro 1,000."
                ),
            ),
            (
                _("Can I filter RSS feeds with regular expressions?"),
                _(
                    "Yes, on Premium Pro. Title, author, text and URL rules can be regular expressions, like "
                    "iPhone|iPad|Mac to match any of the three, and matching ignores case."
                ),
            ),
            (
                _("Is intelligence training free?"),
                _(
                    "Yes. Like, Dislike and Hide on authors, tags, title words and sites work on every plan, "
                    "one site at a time. URL rules start at Premium, and full text, folder and global "
                    "training at Premium Archive."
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
                    "Click Ask AI in the story toolbar, on the web or in the iPhone, iPad, Mac and Android "
                    "apps. Pick a summary or preset question, or type your own, then follow up."
                ),
            ),
            (
                _("Can NewsBlur summarize articles with AI?"),
                _(
                    "Yes. Ask AI summarizes any story in one sentence, bullet points or a full paragraph. "
                    "Daily Briefing summarizes your top stories across all feeds on a schedule."
                ),
            ),
            (
                _("Which AI models does NewsBlur use?"),
                _(
                    "Ask AI offers Claude Sonnet 5.6, GPT-6 Luna, Gemini 4 Helium and Grok 4.7. NewsBlur "
                    "remembers your choice, and Re-ask tries another model. If you host NewsBlur yourself, "
                    "point Ask AI at any OpenAI-compatible server, such as Ollama, vLLM, LM Studio or "
                    "OpenRouter."
                ),
            ),
            (
                _("Can AI fact check a news story?"),
                _(
                    "Fact check this story is one of Ask AI's preset questions. It flags the claims in a "
                    "story that look worth verifying."
                ),
            ),
            (
                _("How many Ask AI questions do I get?"),
                _(
                    "Free and Premium get 1 question a week, reset on Sunday. Premium Archive ($99 a year) "
                    "and Premium Pro ($29 a month) get 100 a day, reset at midnight in your time zone."
                ),
            ),
            (
                _("Does NewsBlur use my reading to train AI?"),
                _(
                    "No. The story and your question go only to the AI provider you picked. NewsBlur doesn't "
                    "use your reading or questions to train models or for anything else."
                ),
            ),
            (
                _("Can I turn Ask AI off?"),
                _(
                    "Yes. Open Preferences and turn off Ask AI under Story buttons, and the button leaves "
                    "the story toolbar."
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
                    "Click Daily Briefing in the sidebar, choose Daily and Morning, and generate it. New "
                    "briefings arrive at 8:30 AM your time in your sidebar, and by email if you turn that "
                    "on."
                ),
            ),
            (
                _("Can I get a daily email digest of my RSS feeds?"),
                _(
                    "Yes. Turn on email notifications and each briefing arrives as a formatted email with "
                    "site icons, section icons and classifier pills, built for Gmail, Apple Mail and "
                    "Outlook."
                ),
            ),
            (
                _("Can I schedule when my news summary arrives?"),
                _(
                    "Yes: once, twice or three times a day, or weekly on the day you pick. Briefings arrive "
                    "at 8:30 AM, 12:30 PM and 5:00 PM your time, and no story repeats on the same day."
                ),
            ),
            (
                _("How does NewsBlur decide what goes in my briefing?"),
                _(
                    "It scores stories by trending read time, feed engagement, how often you read each site, "
                    "your intelligence training and recency. You pick which of the six sections appear, "
                    "their order, and up to five keyword sections."
                ),
            ),
            (
                _("Which AI models can write my Daily Briefing?"),
                _(
                    "Claude Sonnet 5.6, GPT-6 Luna, Gemini 4 Helium or Grok 4.7, as in Ask AI. Story "
                    "content goes to the provider you pick, and NewsBlur doesn't use your data to train "
                    "models."
                ),
            ),
            (
                _("Does Daily Briefing work in the NewsBlur apps?"),
                _(
                    "Yes, on the web and in the iPhone, iPad, Mac and Android apps, where it reads like a "
                    "regular feed. Push notifications for new briefings work on all of them."
                ),
            ),
            (
                _("What plan do I need for Daily Briefing?"),
                _(
                    "Every plan, including Free, can preview Daily Briefing with a few top stories. Full "
                    "briefings with every section, keyword sections and scheduled delivery need Premium "
                    "Archive ($99 a year) or Premium Pro ($29 a month)."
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
                    "Drag feeds between folders in the feed list, right-click a folder to rename it or nest "
                    "subfolders, or right-click a site and choose Change folders. Reorganize with AI "
                    "proposes a whole new arrangement for you to approve."
                ),
            ),
            (
                _("Can AI organize my RSS feeds?"),
                _(
                    "Yes. In Organize Sites, lock folders to leave alone, choose Tidy, Reorganize or Start "
                    "fresh, and press Propose changes. 700 sites take about a minute and a half, and nothing "
                    "changes until you Apply."
                ),
            ),
            (
                _("How do I clean up dead RSS feeds?"),
                _(
                    "Reorganize with AI finds sites failing to fetch with no story in six months, set to "
                    "unsubscribe, and sites quiet for two years, set to mute. Switch either group, or any "
                    "site, to Keep, Mute or Unsubscribe before applying."
                ),
            ),
            (
                _("What can I do when a folder has too many feeds?"),
                _(
                    "Set the slider in Reorganize with AI to the most sites a folder should hold, and the "
                    "proposal splits larger folders. Setup shows which folders are over it now."
                ),
            ),
            (
                _("Can I rename and merge feed folders?"),
                _(
                    "Yes. Right-click a folder in the feed list to rename it. Reorganize with AI, in "
                    "Reorganize mode, can also add, rename, merge, nest and remove folders, and moved or "
                    "renamed folders keep their icon, saved searches and settings."
                ),
            ),
            (
                _("Can I undo folder changes?"),
                _(
                    "Yes. After you apply, Undo puts your folders back for 30 days, until another proposal "
                    "is applied. It unmutes sites and drops suggested ones, but can't resubscribe you to "
                    "sites you unsubscribed from. The backup email lists those."
                ),
            ),
            (
                _("What plan do I need for Reorganize with AI?"),
                _(
                    "Any account, including Free, can get and review one proposal a month. Applying it takes "
                    "Premium Archive ($99 a year) or Premium Pro ($29 a month)."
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
                    "Story clustering shows the same story from different feeds once, with the other "
                    "versions folded underneath. It's on by default, and Premium Archive and Premium Pro can "
                    "mark duplicates read when you read one."
                ),
            ),
            (
                _("Does NewsBlur deduplicate RSS stories across feeds?"),
                _(
                    "Yes. It groups duplicates rather than deleting them: the highest-scoring version leads "
                    "and any other site's version stays a click away. Clustering runs whenever a feed "
                    "updates."
                ),
            ),
            (
                _("How does NewsBlur know two stories are the same?"),
                _(
                    "Title only matching groups titles identical once lowercased and stripped of "
                    "punctuation, plus fuzzy matches on overlapping significant words. Title + related also "
                    "finds the same event under different headlines."
                ),
            ),
            (
                _("Can I mark duplicate stories as read automatically?"),
                _(
                    "Yes, on Premium Archive and Premium Pro: Mark all as read under Story clustering in the "
                    "feed options popover, or Mark duplicates as read in Preferences. It's off by default."
                ),
            ),
            (
                _("Can I turn story clustering off?"),
                _(
                    "Yes. Choose Keep stories separate in the feed options popover, or Disable story "
                    "clustering in Preferences."
                ),
            ),
            (
                _("What plan do I need for story clustering?"),
                _(
                    "Free and Premium see clusters on popular feeds that already have cluster data, mostly "
                    "widely subscribed news feeds. Premium Archive ($99 a year) and Premium Pro ($29 a "
                    "month) cluster all your feeds and unlock every setting."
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
                    "Yes. Press Listen on any story in NewsBlur, or y on the web, and it reads the headline, "
                    "then each paragraph, highlighting as it goes, then starts the next story."
                ),
            ),
            (
                _("Can I listen to my newsletters?"),
                _(
                    "Yes. Newsletters sent to your NewsBlur address are stories like any other, so Listen "
                    "reads them aloud. For summary-only feeds, it fetches and reads the full article."
                ),
            ),
            (
                _("Does NewsBlur have a podcast player?"),
                _(
                    "Yes. Podcast episodes play in NewsBlur's player with Play, Play Next and Play Last, "
                    "sharing Listen's Up Next queue. Your place is saved to your account, and playback works "
                    "on every plan, including Free."
                ),
            ),
            (
                _("Which voices does Listen use?"),
                _(
                    "Voices from ElevenLabs: ten recommended for each of 21 languages, and the rest "
                    "searchable by gender, age, accent and style. Speed goes from 0.5× to 3× without "
                    "changing the pitch."
                ),
            ),
            (
                _("Can Listen play over my music?"),
                _(
                    "Yes, on iPhone, iPad and Android: turn on Play over other audio in Now Playing and "
                    "Listen reads over Apple Music or Spotify, lowering the music. Mac apps already play "
                    "over each other."
                ),
            ),
            (
                _("How much listening is included?"),
                _(
                    "Free and Premium get 60-second previews. Premium Archive ($99 a year) includes 1 hour a "
                    "month, Premium Archive Extra ($159 a year) 10 hours a month, and Premium Pro ($29 a "
                    "month) 10 hours a week. Audio already made doesn't count."
                ),
            ),
            (
                _("Does Listen keep playing with the screen off?"),
                _(
                    "Yes, on iPhone, iPad and Android, even when you lock your phone or switch apps, with "
                    "lock screen, Control Center and Android media controls. Headphone buttons play and "
                    "pause."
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
                    "Yes. Press Save or s on any story and it goes into Saved Stories in your feed list, on "
                    "every plan including Free."
                ),
            ),
            (
                _("Is there a limit on saved stories?"),
                _(
                    "No. Save as many as you want, and they're never deleted, even if you change plans. "
                    "Highlights and private notes stay with them."
                ),
            ),
            (
                _("How do I tag saved stories?"),
                _(
                    "On Premium and up, type tags in the box that opens when you save. It starts with the "
                    "site's folder names, and a button adds the story's own tags."
                ),
            ),
            (
                _("Can I highlight text in articles?"),
                _(
                    "Yes. Select text in any story and choose Highlight. Highlighted stories collect under a "
                    "Highlights tag, and any saved story can hold a private note."
                ),
            ),
            (
                _("Can I get an RSS feed of my saved stories?"),
                _(
                    "Yes, on Premium and up. Every tag has its own RSS feed to share or send to IFTTT, "
                    "Zapier or another reader."
                ),
            ),
            (
                _("How do I export my saved stories?"),
                _(
                    "Use a tag's RSS feed, or IFTTT or Zapier to send saved or tagged stories to Instapaper, "
                    "Readwise, Notion or Evernote. Synced reading apps and the NewsBlur API see them too."
                ),
            ),
            (
                _("What plan do I need?"),
                _(
                    "Saving, highlights and private notes work on every plan, including Free. Tags, tag RSS "
                    "feeds and saved story search need Premium ($36 a year) or higher."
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
                    "Paste the channel's address, like youtube.com/@name or youtube.com/channel/ and its ID, "
                    "into Add Site. Each new video then arrives as a story. YouTube's own feed address works "
                    "too."
                ),
            ),
            (
                _("Can I follow a YouTube playlist by RSS?"),
                _(
                    "Yes. Paste the playlist's address, with playlist?list= in it, into Add Site, and each "
                    "video added becomes a new story."
                ),
            ),
            (
                _("Can I watch YouTube videos in my RSS reader?"),
                _(
                    "Yes. Every video story has the YouTube player, the length, view count and description. "
                    "On the web, the mini media player keeps a video playing as you read."
                ),
            ),
            (
                _("Do I need a YouTube account to follow channels?"),
                _("No. NewsBlur fetches each channel's new videos, so you only need a NewsBlur account."),
            ),
            (
                _("How do I turn on captions for YouTube videos?"),
                _(
                    "Open Preferences, choose Stories and check YouTube Captions. Every YouTube video in "
                    "your stories then starts with captions, if it has them."
                ),
            ),
            (
                _("Can I hide short videos from a YouTube channel?"),
                _(
                    "Yes. Every video under three minutes is tagged short video. Hide that tag in the "
                    "intelligence trainer and they stay hidden. On Premium Archive and Premium Pro, one rule "
                    "can cover every channel."
                ),
            ),
            (
                _("Is following YouTube channels free?"),
                _(
                    "Yes, on every plan including Free, and each channel or playlist counts as one site. "
                    "Free follows up to 64 sites, Premium ($36 a year) 1,024 and Premium Archive ($99 a "
                    "year) 4,096."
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
                    "On the web, open Manage, Import or upload sites and click Upload OPML File. NewsBlur "
                    "adds your sites and folders in the background and emails you when done."
                ),
            ),
            (
                _("How do I switch from Feedly to another RSS reader?"),
                _(
                    "In Feedly, open Settings, Organize Sources and click Export OPML. Upload it in NewsBlur "
                    "under Manage, Import or upload sites, and your feeds and folders come over."
                ),
            ),
            (
                _("How do I export my Inoreader subscriptions as OPML?"),
                _(
                    "In Inoreader, open Preferences, Import/Export and click Export Subscriptions to save an "
                    ".opml file. Upload it in NewsBlur under Manage, Import or upload sites."
                ),
            ),
            (
                _("What is an OPML file?"),
                _(
                    "A plain text file listing your RSS subscriptions and their folders. Almost every RSS "
                    "reader exports and imports one, which is how feeds move between readers."
                ),
            ),
            (
                _("Do my folders come over when I import?"),
                _(
                    "Yes, including folders inside folders and your site names. A folder matching one of "
                    "yours merges into it, and no site is added twice."
                ),
            ),
            (
                _("How do I export my feeds from NewsBlur?"),
                _(
                    "Open Account or Preferences and click Download OPML next to Backup your sites. You get "
                    "every site and folder, ready for another reader or as a backup."
                ),
            ),
            (
                _("Can I import OPML on my iPhone or Android phone?"),
                _(
                    "Yes. New accounts in the iPhone, iPad and Android apps start setup with Import OPML. "
                    "Otherwise open Import or upload sites from the iOS menu or Import and feed bundles from "
                    "the Android menu."
                ),
            ),
            (
                _("Is OPML import and export free?"),
                _(
                    "Yes, on every plan. Free follows up to 64 sites, and every new account starts with a 30 "
                    "day Premium trial for up to 1,024, no credit card needed."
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
                    "Yes. NewsBlur Premium Archive keeps every story from every site you follow, forever, "
                    "and back-fills a feed's available older stories when you subscribe."
                ),
            ),
            (
                _("How long does NewsBlur keep stories unread?"),
                _(
                    "14 days on Free and 30 on Premium. Premium Archive and Premium Pro let you choose 1 to "
                    "365 days per feed or folder, or Never."
                ),
            ),
            (
                _("How far back does the archive go?"),
                _(
                    "Subscribing back-fills a feed's entire available history, and every story after that is "
                    "kept forever."
                ),
            ),
            (
                _("Can NewsBlur back-fill old stories from a feed?"),
                _(
                    "Yes, on Premium Archive and Premium Pro. NewsBlur requests a feed's older pages, which "
                    "works for WordPress and a few other blogging tools, and follows older page links "
                    "published under RFC 5005. An email then shows how much your archive grew."
                ),
            ),
            (
                _("Can I see stories from a specific date?"),
                _(
                    "Yes. In the feed options popover, set Filter by date range: a Newer date, an Older date "
                    "or both, or 1d, 1w, 1m or 1y. It works on feeds, folders, saved and read stories."
                ),
            ),
            (
                _("What happens if I downgrade from Archive?"),
                _(
                    "Your unread window returns to 30 days on Premium or 14 on Free, and date filters and "
                    "back-filling pause. Your archive is kept for when you upgrade again, and feeds and "
                    "saved stories are never deleted."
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
                    "Yes. NewsBlur searches the titles, full text, authors and tags of stories in a site, a "
                    "folder or all your sites. Search comes with Premium ($36 a year) and up."
                ),
            ),
            (
                _("How do I search across all my feeds?"),
                _(
                    "Open All Site Stories and type in the search bar, or press /. Open a folder or site "
                    "first to search just that."
                ),
            ),
            (
                _("Can I search for a phrase?"),
                _(
                    "Yes: a keyword, a phrase or a combination of words, in a site, a folder or everything "
                    "you follow."
                ),
            ),
            (
                _("How do I find an old article in my RSS reader?"),
                _(
                    "On Premium Archive ($99 a year) and Premium Pro ($29 a month), every archived story is "
                    "searchable, and a date range narrows the results. On Premium, search covers recent "
                    "stories."
                ),
            ),
            (
                _("Can I search saved stories?"),
                _("Yes. Saved stories and their tags are searchable on Premium and up."),
            ),
            (
                _("Can I save a search as a feed?"),
                _(
                    "Yes. Click Save Search above the results and it becomes a feed under Saved Searches, "
                    "updating as new stories match."
                ),
            ),
            (
                _("What plan do I need for search?"),
                _(
                    "Full-text search needs Premium ($36 a year) or higher. Premium Archive and Premium Pro "
                    "search every archived story, with date range filters."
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
                    "NewsBlur has native apps for iPhone, iPad, Mac and Android, currently version 18. In a phone's browser, newsblur.com "
                    "becomes a mobile reader at 768 pixels wide or narrower, with no separate /m/ site."
                ),
            ),
            (
                _("Is there an RSS reader that syncs across devices?"),
                _(
                    "Yes. Sign in on the web, iPhone, iPad, Mac and Android with one account, and live "
                    "updates keep everything in sync."
                ),
            ),
            (
                _("Are the apps free?"),
                _(
                    "Yes. The apps are free to download, and your plan carries across every device. Free "
                    "accounts follow up to 64 sites."
                ),
            ),
            (
                _("Do the apps work offline?"),
                _(
                    "Yes. Stories download in the background for offline reading, and what you read and save "
                    "syncs when you reconnect."
                ),
            ),
            (
                _("Is there a mobile website?"),
                _(
                    "Yes. newsblur.com on any phone switches to a mobile version with sliding screens, story "
                    "swiping and the browser's back gesture, with nothing to install."
                ),
            ),
            (
                _("Can I use third-party apps instead?"),
                _(
                    "Yes. Reeder, NetNewsWire, ReadKit, Unread, lire and Fiery Feeds sync through NewsBlur's "
                    "open API, on every plan including Free."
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
                    "The Model Context Protocol is an open standard for connecting AI agents to tools and "
                    "data, so Claude, Codex and other assistants can work with NewsBlur for you."
                ),
            ),
            (
                _("How do I connect Claude to my RSS feeds?"),
                _(
                    "In Claude Code, run claude mcp add --transport http newsblur https://newsblur.com/mcp/. "
                    "In Claude Desktop, add a newsblur server with the URL https://newsblur.com/mcp/ to "
                    "claude_desktop_config.json under mcpServers. On first use, a browser window opens to "
                    "log in and authorize access."
                ),
            ),
            (
                _("What can an AI agent do with my NewsBlur?"),
                _(
                    "The MCP server gives it 28 tools: read stories and history, save and tag articles, mark stories read, "
                    "train classifiers, manage notifications, search your Reading Archive, browse shared and "
                    "trending stories, and subscribe to feeds."
                ),
            ),
            (
                _("Is my data safe?"),
                _(
                    "The MCP server uses OAuth 2.0, like third-party apps: you authorize access in your "
                    "browser, can revoke it any time, and the server never stores your credentials."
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
                    "Check three things: an active Premium Archive or Premium Pro subscription, the server "
                    "URL https://newsblur.com/mcp/ with the trailing slash, and removing and re-adding the "
                    "connector for a fresh OAuth 2.0 login in the browser."
                ),
            ),
            (
                _("Should I use the MCP server or the CLI skill?"),
                _(
                    "Use the NewsBlur CLI skill if your tool supports skills: it returns formatted text and "
                    "used about a third of the tokens in testing. Otherwise use the MCP server."
                ),
            ),
            (
                _("Want more MCP features?"),
                _(
                    "Post ideas for new tools or workflows on the NewsBlur support forum at "
                    "forum.newsblur.com and we'll consider them for a future release."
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
                    "Yes. Install it with uv pip install newsblur-cli or pip install newsblur-cli, log in "
                    "with newsblur auth login, and newsblur stories list shows your unread stories. It needs "
                    "Premium Archive or Premium Pro."
                ),
            ),
            (
                _("How does authentication and readonly safety mode work?"),
                _(
                    "Running newsblur auth login opens your browser for OAuth and stores your token at "
                    "~/.config/newsblur/. newsblur auth readonly --on blocks all writes (saving, sharing, "
                    "training, subscribing, marking read), and turning it off logs you out and requires a "
                    "browser login."
                ),
            ),
            (
                _("Can I get my RSS stories as JSON?"),
                _(
                    "Yes. Every command takes --json for structured output and --raw for unformatted text, "
                    "ready for jq or scripts."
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
                    "The CLI (newsblur-cli) is a standalone terminal tool with 25 commands, --json output "
                    "and a readonly mode for scripts and local agents. The hosted MCP server at "
                    "https://newsblur.com/mcp/ gives AI clients like Claude and Codex 28 tools, including "
                    "Reading Archive search, shared and trending stories, and notifications."
                ),
            ),
            (
                _("How do I teach my AI agent the CLI?"),
                _(
                    "Run npx skills add samuelclay/newsblur-cli-skill to teach your agent every command and "
                    "flag, in Claude Code, Cursor, Windsurf or any tool supporting the Skills standard."
                ),
            ),
            (
                _("Want more CLI features?"),
                _(
                    "Post ideas for new commands or workflows on the NewsBlur support forum at "
                    "forum.newsblur.com and we'll consider them for a future release."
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
                    "NewsBlur follows RSS feeds, websites without feeds, email newsletters, YouTube "
                    "channels, Reddit and X. Train it to highlight the stories you want and hide the rest. "
                    "It also searches, saves, archives and reads stories aloud, on the web, iPhone, iPad, "
                    "Mac and Android."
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
                    "Yes. Press ? on the web to see every shortcut: j and k move between stories, n and p "
                    "jump to the next and previous unread story, s saves, shift+s shares and t trains. On "
                    "Premium, change any key or use the keys of Google Reader, Feedly, Inoreader or Vim."
                ),
            ),
            (
                _("Does NewsBlur have a dark mode?"),
                _(
                    "Yes. The web has Light, Warm, Gray and Dark themes. Auto switches between a light and a "
                    "dark theme you pick to follow your system appearance, on the web, iOS, Mac and Android."
                ),
            ),
            (
                _("Can NewsBlur notify me when a site posts a new story?"),
                _(
                    "Yes, on Premium and up. Turn on notifications for a site and they arrive in the "
                    "browser, by email or on iOS, Mac and Android, for every story or only the ones your "
                    "training likes. Premium Archive and Premium Pro can also notify you when one training "
                    "rule matches."
                ),
            ),
            (
                _("Can I read the full article when a feed only shows a summary?"),
                _(
                    "Yes. On Premium and up, Text view fetches the full story from the original website and "
                    "formats it cleanly. On every plan, Original Site view shows the website itself inside "
                    "NewsBlur."
                ),
            ),
            (
                _("Can I see what changed in an article after it was published?"),
                _(
                    "Yes. Track Changes shows how a story was revised after it was first published, with "
                    "additions in green and removals in red, which helps with developing news and corrected "
                    "articles."
                ),
            ),
            (
                _("How do I share stories with friends in NewsBlur?"),
                _(
                    "Share a story, with a comment if you like, and it goes on your blurblog, a public page "
                    "anyone can follow on the web or by RSS. Follow friends to see and comment on what they "
                    "share. On Premium, your blurblog can be private."
                ),
            ),
        ),
    },
    "best-rss-reader": {
        "title": _("Best RSS Readers and Personal News Apps (2026) | NewsBlur"),
        "description": _(
            "Compare the best RSS readers and news apps in 2026: NewsBlur, Feedly, Inoreader, Feedbin, "
            "Readwise Reader, NetNewsWire, FreshRSS and Miniflux on price, offline reading, AI and open source."
        ),
        "image": "welcome/welcome-mac.png",
        "faq": (
            (
                _("What is the best RSS reader in 2026?"),
                _(
                    "For most readers who want full control over blogs, news sites, newsletters, YouTube "
                    "and podcasts without algorithms, NewsBlur offers intelligence training, native apps for "
                    "iPhone, iPad, Mac and Android, optional AI briefings, Listen read-aloud and MIT open "
                    "source code, free for 64 sites and $36 a year for Premium. Feedbin ($70/yr) is minimal, "
                    "Inoreader ($90/yr) excels at rule automation, and NetNewsWire is free on Apple devices."
                ),
            ),
            (
                _("Which news feed app groups favorite topics into one chronological feed?"),
                _(
                    "NewsBlur organizes any mix of blogs, news sites, email newsletters, YouTube channels "
                    "and subreddits into topic folders, reads an entire folder in chronological order with "
                    "River of News, and uses Story Clustering to fold duplicate headlines together."
                ),
            ),
            (
                _("What is a user-friendly news feed app with offline reading?"),
                _(
                    "NewsBlur's free iPhone, iPad, Mac and Android apps cache full article text and images "
                    "in the background for offline reading on flights or commutes, then sync your read and "
                    "saved stories when you reconnect."
                ),
            ),
            (
                _("Which daily news briefing works if I only want a few essential stories a day?"),
                _(
                    "NewsBlur's Daily Briefing summarizes the top stories from your own RSS feeds once, "
                    "twice or three times a day, or weekly, in sections you pick, delivered in the sidebar "
                    "or by email so you can catch up in minutes without scrolling."
                ),
            ),
            (
                _("What is the best free RSS reader?"),
                _(
                    "NewsBlur's free plan follows up to 64 sites across the web, iPhone, iPad, Mac and "
                    "Android, including Reddit feeds, YouTube channels, email newsletters, podcasts and "
                    "basic intelligence training, plus a 30 day Premium trial. NetNewsWire is free on Apple "
                    "devices, and FreshRSS and Miniflux are free if you self-host."
                ),
            ),
            (
                _("Which RSS reader works best on Windows, Linux, Mac, iPhone and Android?"),
                _(
                    "NewsBlur runs in any browser or installable web app on Windows, Linux and Chromebook, "
                    "includes a command-line client for Linux, and syncs live with native apps for iPhone, "
                    "iPad, Mac and Android."
                ),
            ),
            (
                _("Which RSS readers support AI agents and MCP?"),
                _(
                    "NewsBlur includes a hosted MCP server at https://newsblur.com/mcp/ with 28 tools and "
                    "OAuth 2.0 for Claude, Codex and Cursor, plus a standalone CLI tool with a readonly "
                    "safety mode and an AI agent skill."
                ),
            ),
            (
                _("Can I move my subscriptions between RSS readers later?"),
                _(
                    "Yes. Every major RSS reader supports OPML export and import. In NewsBlur, download your "
                    "OPML backup any time on every plan, including Free."
                ),
            ),
        ),
    },
    "alt-flipboard-google-news": {
        "title": _("Flipboard & Google News Alternative Without Ads | NewsBlur"),
        "description": _(
            "Replace Flipboard, Google News and Apple News with an ad-free, chronological news reader. "
            "Magazine and Grid views, keyword alerts and daily briefings from sources you pick."
        ),
        "image": "features/layouts.png",
        "faq": (
            (
                _("What is the best Flipboard alternative without ads?"),
                _(
                    "NewsBlur gives you photo-forward Magazine and Grid layouts like Flipboard, with zero "
                    "ads, no algorithmic ranking and full control over which publications, newsletters and "
                    "YouTube channels appear. Free for 64 sites and $36 a year for Premium."
                ),
            ),
            (
                _("What is a good Google News alternative without algorithms?"),
                _(
                    "NewsBlur replaces Google News's opaque ranking with chronological feeds from the "
                    "outlets you choose, Story Clustering to group duplicate coverage of the same event, and "
                    "intelligence training so you highlight topics you care about and hide the rest."
                ),
            ),
            (
                _("How do I replace Google News Alerts and track multiple keywords?"),
                _(
                    "Create Saved Searches in NewsBlur to turn any keyword or phrase search across your "
                    "feeds into a live feed, or add training rules with per-classifier notifications on "
                    "Premium Archive and Premium Pro. You can also subscribe directly to Google News RSS "
                    "search feeds."
                ),
            ),
            (
                _("Does NewsBlur have a magazine layout like Flipboard?"),
                _(
                    "Yes. NewsBlur includes five story layouts (Magazine, Grid, Split, List and Full) that "
                    "you can set differently for each folder or site across the web, iOS, iPad, Mac and "
                    "Android."
                ),
            ),
            (
                _("How does NewsBlur compare to Apple News?"),
                _(
                    "Apple News only runs on Apple devices, limits you to partner publishers and shows ads "
                    "even on paid Apple News+ ($12.99/month). NewsBlur works on Apple, Android, Windows, "
                    "Linux and the web, follows any public site or newsletter, has zero ads and starts free "
                    "(Premium is $36 a year)."
                ),
            ),
            (
                _("How do I find good news sources if I am leaving Flipboard or Google News?"),
                _(
                    "Open Add + Discover Sites in NewsBlur to browse over 63,000 verified news sites, blogs, "
                    "newsletters, podcasts, YouTube channels and subreddits by topic, or use Describe Feeds "
                    "to describe what you want to read in plain English."
                ),
            ),
            (
                _("Is NewsBlur free?"),
                _(
                    "Yes. Follow up to 64 sites free forever across the web, iPhone, iPad, Mac and Android, "
                    "with a 30 day Premium trial and no ads."
                ),
            ),
        ),
    },
    "compare-rss-readers": {
        "title": _("Compare RSS Readers: Feedly vs Feedbin vs Inoreader | NewsBlur"),
        "description": _(
            "Side-by-side 2026 comparison of Feedly, Feedbin, Inoreader, NewsBlur, FreshRSS, Miniflux, "
            "Readwise Reader, Reeder and NetNewsWire on price, features and open source."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("Feedly vs Feedbin vs NewsBlur: which should I pick?"),
                _(
                    "Pick Feedbin ($70/yr, no free plan) for a minimal web and iOS reader. Pick Feedly "
                    "($72/yr Pro, $144/yr Pro+) if you want team boards or enterprise threat-intel feeds. "
                    "Pick NewsBlur (Free for 64 sites, $36/yr Premium, $99/yr Archive) if you want half the "
                    "price, visual intelligence training, Listen, native Mac and Android apps, Ask AI and "
                    "MIT open source code."
                ),
            ),
            (
                _("Inoreader vs Feedly vs NewsBlur: how do prices compare?"),
                _(
                    "NewsBlur Premium is $36 a year for 1,024 sites, Feedly Pro is $72 a year, and "
                    "Inoreader Pro is $90 a year for 2,500 feeds. For AI, Web Feeds and permanent story "
                    "archiving, NewsBlur Premium Archive is $99 a year against $144 for Feedly Pro+."
                ),
            ),
            (
                _("FreshRSS vs Miniflux vs NewsBlur: which open source RSS reader is best?"),
                _(
                    "Miniflux (~128 MB RAM, Apache 2.0) and FreshRSS (~256 MB RAM, AGPL-3.0) are lightweight "
                    "self-hosted servers that rely on third-party mobile apps. NewsBlur (MIT) needs 2 to "
                    "4 GB of RAM to self-host, offers an official hosted service with a free plan, and "
                    "includes official iOS, Mac and Android apps, training, Listen, AI and MCP."
                ),
            ),
            (
                _("Reeder vs Feedly vs NewsBlur: how do they work together?"),
                _(
                    "Reeder is a native Apple client app rather than a cloud feed fetcher. Instead of "
                    "choosing between Reeder and NewsBlur, connect Reeder to your NewsBlur account for free "
                    "through the open sync API so your feeds sync across Apple, web and Android."
                ),
            ),
            (
                _("Can I use NetNewsWire on Android or Windows?"),
                _(
                    "NetNewsWire only runs on Mac, iPhone and iPad. Connecting NetNewsWire to a free or "
                    "paid NewsBlur account lets you keep NetNewsWire on Apple devices while reading synced "
                    "feeds in NewsBlur on Android, Windows, Linux and the web."
                ),
            ),
            (
                _("Which RSS reader has the best email newsletter support?"),
                _(
                    "NewsBlur gives every account, including Free, a unique @newsletters.newsblur.com "
                    "address. Feedbin includes newsletter addresses at $70 a year, Inoreader includes them "
                    "on Pro ($90/yr), and Feedly requires Pro+ ($144/yr)."
                ),
            ),
            (
                _("Which RSS reader is best for switching away from Feedly or Inoreader?"),
                _(
                    "NewsBlur imports OPML files from Feedly, Inoreader, Feedbin, The Old Reader and Google "
                    "Reader in seconds on every plan, keeping your folders and supporting Feedly and "
                    "Inoreader keyboard shortcut presets."
                ),
            ),
        ),
    },
    "web-windows-linux": {
        "title": _("RSS Reader for Web, Windows and Linux | NewsBlur"),
        "description": _(
            "Use NewsBlur on Windows, Linux, Chromebook and any browser as a fast web app or desktop PWA, "
            "or read in the Linux terminal with newsblur-cli. Syncs with iOS, Mac and Android."
        ),
        "image": "welcome/welcome-mac.png",
        "faq": (
            (
                _("What is the best free news and RSS reader for Windows in 2026?"),
                _(
                    "NewsBlur runs as a full desktop web reader in Edge, Chrome and Firefox on Windows and "
                    "installs as a standalone taskbar app window. Free accounts follow up to 64 sites with "
                    "keyboard shortcuts, email newsletters, YouTube, Reddit and dark mode, synced with "
                    "iPhone and Android."
                ),
            ),
            (
                _("Does NewsBlur work on Linux?"),
                _(
                    "Yes. Use NewsBlur in any Linux browser, install it as a Chrome or Chromium web app, or "
                    "read and script feeds directly in the terminal with newsblur-cli. You can also "
                    "self-host NewsBlur on Linux with Docker Compose."
                ),
            ),
            (
                _("Can I install NewsBlur as a desktop app on Windows or Chromebook?"),
                _(
                    "Yes. Open newsblur.com in Edge or Chrome and click Install NewsBlur in the address bar "
                    "or browser menu to run it in its own window with desktop notifications and full "
                    "keyboard navigation."
                ),
            ),
            (
                _("Can I read Substack and email newsletters in NewsBlur on Windows or Linux?"),
                _(
                    "Yes. Subscribe to Substack, Beehiiv, Ghost or any email newsletter with your unique "
                    "@newsletters.newsblur.com address, or auto-forward from Gmail, and read them beside "
                    "your RSS feeds on every device."
                ),
            ),
            (
                _("Does the NewsBlur web reader work offline?"),
                _(
                    "The web reader syncs live while connected. For full offline reading with cached article "
                    "text and images on flights or commutes, pair it with the free native NewsBlur apps on "
                    "iPhone, iPad, Mac and Android."
                ),
            ),
            (
                _("Does NewsBlur sync with third-party desktop apps on Windows or Mac?"),
                _(
                    "Yes. NewsBlur's open REST API is free on every plan and syncs with Reeder, "
                    "NetNewsWire, ReadKit, Unread, Fiery Feeds and other compatible clients."
                ),
            ),
            (
                _("Is the NewsBlur web reader free?"),
                _(
                    "Yes. Follow up to 64 sites free forever, with a 30 day Premium trial for up to 1,024 "
                    "sites, full-text search and River of News."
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
                    "Yes. RSS is an open standard and following a feed costs nothing. NewsBlur's free plan "
                    "follows up to 64 sites, new accounts get a 30 day Premium trial, and Premium is $36 a "
                    "year for up to 1,024 sites, full-text search and River of News."
                ),
            ),
            (
                _("Does every website have an RSS feed?"),
                _(
                    "Most blogs, news sites, podcasts and YouTube channels publish an RSS or Atom feed, but "
                    "some don't. On Premium Archive and Premium Pro, Web Feeds analyzes any public web page "
                    "and finds 3 to 5 story patterns you can follow like a feed."
                ),
            ),
            (
                _("How do I find a website's RSS feed URL?"),
                _(
                    "Paste the site's regular address into Add Site in NewsBlur and it finds the RSS or Atom "
                    "feed, or browse over 63,000 sites in Add + Discover Sites."
                ),
            ),
            (
                _("What is the difference between RSS and Atom?"),
                _(
                    "RSS and Atom are both formats a website uses to publish a feed of its new posts. "
                    "NewsBlur reads both, so it doesn't matter which one a site uses."
                ),
            ),
            (
                _("What is an RSS subscription or OPML file?"),
                _(
                    "Subscribing to a feed tells your reader to check that site for new posts. An OPML file "
                    "lists all your subscriptions and folders, and any reader can import it. In NewsBlur, "
                    "upload one from the Manage menu under Import or upload sites, and download yours with "
                    "Download OPML in Account or Preferences."
                ),
            ),
            (
                _("Can I sync RSS feeds across web, mobile web, iPhone, iPad, Mac and Android?"),
                _(
                    "Yes. NewsBlur syncs your sites, unread counts, saved stories and training across the "
                    "web, the mobile web, the iPhone, iPad, Mac and Android apps, and third-party apps like "
                    "Reeder, NetNewsWire and Unread."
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
                    "Reeder, ReadKit, Unread, NetNewsWire, Fiery Feeds, lire and other readers sync with "
                    "NewsBlur through its open API, on every plan including Free. Your subscriptions, read "
                    "stories, saved stories and training stay in sync with NewsBlur's own apps."
                ),
            ),
            (
                _("Does Reeder or NetNewsWire sync with NewsBlur?"),
                _(
                    "Yes. Reeder and NetNewsWire both support NewsBlur's sync API on any plan, including "
                    "Free, and what you read in them stays in sync with NewsBlur."
                ),
            ),
            (
                _("Does NewsBlur work with IFTTT and Zapier?"),
                _(
                    "Yes, on every plan. IFTTT and Zapier connect NewsBlur to dozens of services, sending "
                    "saved or focused stories to Readwise, Instapaper, Notion, Slack, email or a webhook as "
                    "they arrive or match your training."
                ),
            ),
            (
                _("How do I send RSS stories to Slack?"),
                _(
                    "Use IFTTT or Zapier with NewsBlur, on any plan. A trigger can watch a saved story tag, "
                    "blurblog, folder or site, or only your unread focus stories, and send each new story to "
                    "Slack."
                ),
            ),
            (
                _("Does NewsBlur support OPML import and export?"),
                _(
                    "Yes, on every plan including Free. Open the Manage menu, choose Import or upload sites, "
                    "then Upload OPML File to import from Feedly, Inoreader, Feedbin or any other reader. To "
                    "export, click Download OPML in Account or Preferences."
                ),
            ),
            (
                _("Does NewsBlur have an API and self-serve OAuth?"),
                _(
                    "Yes. NewsBlur's REST API is free on every plan and documented at newsblur.com/api. "
                    "Registering OAuth applications needs Premium Pro, and people who connect their accounts "
                    "to your app can be on any plan."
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
                    "Yes. Every saved story tag has its own RSS feed on Premium and up, and Premium Archive "
                    "and Premium Pro can also export any folder's trained stories as an RSS feed."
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
                    "Yes. NewsBlur's open source REST API covers a reader's sites, folders, unread counts, "
                    "stories, saved stories and intelligence classifiers. NewsBlur's own apps use it, and it "
                    "works on every plan with no API key, though every request must be signed in."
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
                    "With Premium Pro, open Account on the web, choose OAuth applications and create one "
                    "with your app's name, website and redirect URL. You get a client ID and secret right "
                    "away; copy the secret, since NewsBlur shows it once. People who connect can use any "
                    "plan."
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
                    "The API guidelines ask you to be considerate and not hammer NewsBlur's servers: poll "
                    "/reader/refresh_feeds for unread counts at most once a minute. Apps that break the "
                    "spirit of the guidelines can be blocked without advance warning."
                ),
            ),
            (
                _("Can I use NewsBlur as the RSS reader API for my app?"),
                _(
                    "Yes. NewsBlur fetches every site, and your app reads the sites and folders, unread "
                    "counts, stories and original text through the API. Reeder, NetNewsWire and other "
                    "readers sync with NewsBlur this way."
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
                    "Yes. The free plan follows up to 64 sites, with real-time RSS updates, training on each "
                    "site including Hide, email newsletters, Reddit feeds, X feeds with usage billing, "
                    "podcast playback and 60-second Listen previews, blurblog sharing, 21 languages, and the "
                    "web, mobile web, iOS, iPad, macOS and Android apps. New accounts also get a free 30 day "
                    "Premium trial."
                ),
            ),
            (
                _("Can I try premium features before paying?"),
                _(
                    "Yes. Every new account starts with a free 30 day Premium trial, with every Premium "
                    "feature and no credit card required."
                ),
            ),
            (
                _("Can I switch between plans?"),
                _(
                    "Yes. Upgrade or downgrade any time, and an upgrade is prorated so you only pay the "
                    "difference. Heavy Listen users can also choose Premium Archive Extra, $159 a year, for "
                    "10 hours a month of Listen."
                ),
            ),
            (
                _("What happens to my data if I downgrade?"),
                _(
                    "Your feeds and saved stories are never deleted. Downgrading from Premium Archive "
                    "returns your unread window to 30 days on Premium or 14 days on Free and pauses date "
                    "range filtering and permanent back-fill, and archived stories remain available if you "
                    "upgrade again. If you follow more sites than the lower plan allows, you'll be asked to "
                    "mute the extras."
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
                    "Yes. Open the Manage menu, choose Import or upload sites and upload an OPML file from "
                    "Feedly, Inoreader, Feedbin, Google Reader archives or any other RSS reader. Your feeds "
                    "and folders come over in seconds."
                ),
            ),
            (
                _("Is there a self-hosted option?"),
                _(
                    "Yes. NewsBlur is open source under the MIT license and can be self-hosted with Docker "
                    "Compose by running make or docker compose up. The instructions are in the GitHub "
                    "repository at github.com/samuelclay/NewsBlur."
                ),
            ),
            (
                _("What makes Premium Pro worth $29 a month?"),
                _(
                    "Premium Pro fetches every feed in your account, up to 10,000 sites, every 5 to 15 "
                    "minutes. It also includes 10 hours a week of Listen, 1,000 credits a month for natural "
                    "language classifiers and X feeds, regex classifiers on titles, authors, story text and "
                    "URLs, self-serve OAuth application registration and priority support."
                ),
            ),
            (
                _("Which NewsBlur plan should I choose?"),
                _(
                    "Choose by how many sites you follow and the features you want. Free follows 64 sites. "
                    "Premium follows 1,024 and adds River of News, search and Text view. Premium Archive "
                    "follows 4,096 and adds the story archive, Ask AI, Daily Briefing, Listen and Web Feeds. "
                    "Premium Pro follows 10,000 and fetches every one of them every 5 to 15 minutes."
                ),
            ),
            (
                _("How do I cancel my NewsBlur subscription?"),
                _(
                    "Open Manage, then Account, and cancel your plan there, or in the Apple App Store or "
                    "Google Play if you subscribed in an app. Your account returns to the free plan and your "
                    "feeds and saved stories are never deleted."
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
                    "NewsBlur's free trial lasts 30 days, with every Premium feature and no credit card "
                    "required."
                ),
            ),
            (
                _("Can I upgrade to Archive or Pro later?"),
                _(
                    "Yes, upgrade any time and the rest of your Premium subscription is prorated "
                    "automatically."
                ),
            ),
            (
                _("How do the 10 monthly usage credits work?"),
                _(
                    "Premium includes 10 credits a month, spent first on natural language classifiers and X "
                    "feeds. A credit is 1 cent and covers 50 stories through a text classifier or 10 through "
                    "an image classifier. An X post costs 1 credit, 2 with photos or video and 1 more for a "
                    "quoted post, and profile lookups and empty checks are free. Usage billing keeps classifiers "
                    "and X feeds running past your credits at 1 cent a credit (100 credits is $1), with an "
                    "optional monthly spending limit."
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
                    "Yes. Premium searches your recent stories by keyword or phrase in one site, a folder or "
                    "everything you follow, plus your saved stories and tags. Premium Archive and Premium "
                    "Pro keep every story, so search reaches all of them."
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
                    "Feeds, authenticated feeds, Describe Feeds, Reorganize with AI, Story Clustering across all your feeds, full text, "
                    "folder and global training, the MCP server and CLI, and 100 credits a month."
                ),
            ),
            (
                _("Need more than 1 hour of Listen per month? What is Premium Archive Extra?"),
                _(
                    "Premium Archive Extra is $159 a year: every Premium Archive feature plus 10 hours a "
                    "month of Listen. For even more, Premium Pro ($29 a month) includes 10 hours a week."
                ),
            ),
            (
                _("How far back does the archive go?"),
                _(
                    "When you subscribe to a site, NewsBlur back-fills as much of its history as the site "
                    "makes available. From then on every story is kept and searchable forever, with "
                    "auto-mark-read timers for each site or folder from 1 to 365 days or Never."
                ),
            ),
            (
                _("What happens if I downgrade from Premium Archive?"),
                _(
                    "Your feeds and saved stories are never deleted. Your unread window returns to 30 days "
                    "on Premium or 14 days on Free, date range filtering and permanent back-fill pause, and "
                    "archived stories remain available if you upgrade again."
                ),
            ),
            (
                _("Can I use Ask AI on any story?"),
                _(
                    "Yes. Premium Archive includes up to 100 Ask AI questions a day, with Claude Sonnet 5.6, "
                    "GPT-6 Luna, Gemini 4 Helium and Grok 4.7, on any story in your feeds, archived ones "
                    "included."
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
                    "On Premium Archive and Premium Pro, yes. Every story from every site you follow is "
                    "archived and searchable forever and can stay unread as long as you like. On Free and "
                    "Premium, stories stay unread for 14 and 30 days."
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
                    "On Premium Pro, every feed in your account is checked at least every 15 minutes and "
                    "most every 5, however often the feed publishes."
                ),
            ),
            (
                _("Do users connecting to my OAuth app need Premium Pro?"),
                _(
                    "No. Only registering and managing OAuth applications requires Premium Pro. People "
                    "connecting their NewsBlur accounts to your app can be on any plan, including Free."
                ),
            ),
            (
                _("Can I downgrade from Pro?"),
                _(
                    "Yes, switch to Premium Archive, Premium or Free any time, and your feeds and saved "
                    "stories are never deleted."
                ),
            ),
            (
                _("What is the difference between Premium Pro and Premium Archive?"),
                _(
                    "Premium Archive is $99 a year for 4,096 sites. Premium Pro is $29 a month and adds "
                    "10,000 sites, every feed fetched every 5 to 15 minutes, regex training, 10 hours a week "
                    "of Listen instead of 1 hour a month, 1,000 credits a month instead of 100, OAuth "
                    "application registration and priority support."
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
    "feature-team": {
        "title": _("NewsBlur Premium Team: Shared RSS Reader, Alerts and Enterprise SSO"),
        "description": _(
            "Shared folders, live story triage, verified Slack and Microsoft Teams alerts, branded digests, "
            "team archive search, Ask AI across folders and Enterprise SSO/SCIM."
        ),
        "image": "features/team/team-reader-folder.png",
        "faq": (
            (
                _("How does usage-based team pricing work?"),
                _(
                    "Premium Team is $%(team_base)s a month plus $%(team_per_member)s for each additional "
                    "teammate who actually reads at least one story that month. Premium Team Enterprise is "
                    "$%(enterprise_base)s a month plus $%(enterprise_per_member)s per active teammate. The "
                    "team owner is included in the monthly base, and teammates who read nothing in a month "
                    "cost nothing. You also set a maximum team size so your monthly spend always has a "
                    "predictable ceiling."
                ),
            ),
            (
                _("Are my personal feeds kept private when I join a team?"),
                _(
                    "Yes. Team folders appear in their own pinned section above your personal folders. Your "
                    "private subscriptions, reading history, personal training and saved stories are never "
                    "visible to teammates, never appear in the team library or team search, and are never "
                    "included in team exports."
                ),
            ),
            (
                _("What can team members do compared to the team owner?"),
                _(
                    "NewsBlur uses a flat team model: every active teammate can organize team folders, "
                    "invite teammates, configure notifications, digests, integrations and security, and "
                    "manage billing and purchase orders. Only transferring team ownership to another "
                    "teammate stays tied to the owner account."
                ),
            ),
            (
                _("What does every teammate's account include?"),
                _(
                    "Every active teammate receives full Premium Pro features across Web, Mobile Web, "
                    "iPhone, iPad, Mac and Android: 5 to 15 minute feed fetching, permanent story archive, "
                    "regex and AI classifiers, Ask AI, Daily Briefing, Web Feeds and native widgets. The "
                    "team shares up to 10,000 distinct sites, 10 hours a week of Listen and at least 1,000 "
                    "monthly AI credits (growing by 100 per active teammate)."
                ),
            ),
            (
                _("Can we pay by invoice or purchase order with our Tax ID?"),
                _(
                    "Yes. You can pay monthly by card through Stripe or generate Purchase Order invoices "
                    "with Net 15, 30, 45 or 60 terms directly from the Team Billing tab. Add EU VAT, US EIN, "
                    "GST, ABN or other regional Tax IDs once and they appear automatically on every invoice "
                    "and receipt."
                ),
            ),
            (
                _("What is included in Premium Team Enterprise?"),
                _(
                    "Premium Team Enterprise adds SAML 2.0 and OIDC single sign-on, SCIM directory "
                    "provisioning and IdP group sync, White Label branding on email digests, PDF and Excel "
                    "reports, public pages and intranet widgets, audit log CSV export, real-time SIEM JSON "
                    "and CEF streaming, sign-in history, IP allowlists, configurable data retention and full "
                    "ZIP exports."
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
                    "That depends on what you want. If you want to decide for yourself what to read, with "
                    "native apps for iPhone, iPad, Mac and Android, Listen, a choice of AI models and open "
                    "source code, NewsBlur does it all for half the price of Feedly Pro: $36 a year against "
                    "$72."
                ),
            ),
            (
                _("Is NewsBlur cheaper than Feedly?"),
                _(
                    "Yes. Premium is $36 a year for 1,024 sites, half Feedly Pro's $72, and Premium Archive "
                    "is $99 a year against $144 for Feedly Pro+. Premium Pro is $29 a month for 10,000 "
                    "sites, each fetched every 5 to 15 minutes."
                ),
            ),
            (
                _("Is there a free Feedly alternative?"),
                _(
                    "NewsBlur's free plan follows up to 64 sites on the web, Mobile Web, iOS, Mac and "
                    "Android, with training by author, tag, title and site. New accounts also get a 30 day "
                    "Premium trial, no credit card needed."
                ),
            ),
            (
                _("How do I move my feeds from Feedly to NewsBlur?"),
                _(
                    "In Feedly, open Settings, then Organize Sources, and click Export OPML. In NewsBlur, "
                    "open the Manage menu, choose Import or upload sites and click Upload OPML File. Your "
                    "sites and folders come over, and NewsBlur emails you when the import finishes."
                ),
            ),
            (
                _("How is NewsBlur's intelligence training different from Feedly AI?"),
                _(
                    "NewsBlur puts you in control: you Like, Dislike or Hide authors, tags, titles and "
                    "sites, and on paid plans URLs, full text, natural language text and image classifiers "
                    "and regular expressions. Each story highlights the rule that matched. Feedly emphasizes "
                    "algorithmic topic prioritization."
                ),
            ),
            (
                _("Is there a Feedly alternative with AI?"),
                _(
                    "NewsBlur's Ask AI answers questions about any story with Claude, GPT, Gemini or Grok, "
                    "up to 100 a day on Premium Archive and Premium Pro, and Daily Briefing writes up your "
                    "top stories on a schedule. NewsBlur doesn't use your reading or questions to train "
                    "models."
                ),
            ),
            (
                _("What does NewsBlur Premium Pro offer compared to Feedly?"),
                _(
                    "Premium Pro is $29 a month for 10,000 sites, each fetched every 5 to 15 minutes, with "
                    "10 hours of Listen a week, 1,000 credits a month for natural language classifiers and X "
                    "feeds, regex classifiers, OAuth applications and priority support. Feedly's Enterprise "
                    "plan is priced on request."
                ),
            ),
            (
                _("Is Feedly open source?"),
                _(
                    "No. Feedly is proprietary and closed source. NewsBlur is open source under the MIT "
                    "license: use it at newsblur.com or run your own copy with Docker Compose."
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
                    "In Inoreader, open Preferences, then Import/Export, and click Export Subscriptions to "
                    "download your OPML file. In NewsBlur, open the Manage menu, choose Import or upload "
                    "sites and click Upload OPML File. Your sites and folders come over, and NewsBlur emails "
                    "you when the import finishes."
                ),
            ),
            (
                _("Why switch from Inoreader to NewsBlur?"),
                _(
                    "NewsBlur combines visual intelligence training with natural language text and image "
                    "classifiers, a choice of AI models in Ask AI, Listen, Describe Feeds, Reorganize with "
                    "AI, and an MCP server with 28 tools and a CLI. It has its own apps for iPhone, iPad, "
                    "Mac and Android, and all of it is open source under the MIT license."
                ),
            ),
            (
                _("How do NewsBlur and Inoreader compare on price?"),
                _(
                    "NewsBlur's free plan follows 64 sites, with a 30 day Premium trial for every new "
                    "account, while Inoreader's free plan follows 150 sources. Premium is $36 a year for "
                    "1,024 sites against $90 a year for 2,500 feeds on Inoreader Pro. Premium Archive "
                    "is $99 a year for 4,096 sites and Premium Pro $29 a month for 10,000 sites."
                ),
            ),
            (
                _("How does Premium Archive compare with Inoreader Pro?"),
                _(
                    "Premium Archive is $99 a year for 4,096 sites, and Inoreader Pro is $90 a year for 2,500 "
                    "feeds. Premium Archive keeps every story forever with back-fill and includes Ask AI "
                    "with a choice of models, Daily Briefing, an hour of Listen a month, Web Feeds and 100 credits a month. For more speed, "
                    "Premium Pro fetches each of up to 10,000 feeds every 5 to 15 minutes."
                ),
            ),
            (
                _("Does NewsBlur support regex filters and web feeds like Inoreader?"),
                _(
                    "Yes. Premium Pro has regex classifiers for story titles, authors, text and URLs, beside "
                    "Like, Dislike and Hide and natural language classifiers. Premium Archive and Premium "
                    "Pro include Web Feeds, which typically find 3 to 5 story patterns on a site without "
                    "RSS, plus full text, folder and global training."
                ),
            ),
            (
                _("How does NewsBlur's AI compare to Inoreader's AI?"),
                _(
                    "NewsBlur lets you choose Claude Sonnet 5.6, GPT-6 Luna, Gemini 4 Helium or Grok 4.7 "
                    "for up to 100 Ask AI questions a day, with natural language text and image classifiers, "
                    "Daily Briefing and an MCP server with 28 tools. Inoreader Pro has article "
                    "summaries, questions and suggested tags with a choice of OpenAI, Mistral AI and "
                    "Anthropic. Its MCP servers come from third parties."
                ),
            ),
            (
                _("Is Inoreader open source?"),
                _(
                    "No. Inoreader is closed source, with no native Mac app and no self-hosted option. "
                    "NewsBlur's apps and every backend service are open source under the MIT license, and "
                    "you can run your own copy with Docker Compose."
                ),
            ),
            (
                _("Is there a free Inoreader alternative?"),
                _(
                    "NewsBlur's free plan follows up to 64 sites, with training by author, tag, title and "
                    "site, Reddit feeds, email newsletters and the apps for iPhone, iPad, Mac and Android. "
                    "New accounts also get a 30 day Premium trial, no credit card needed."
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
                    "NewsBlur launched in 2009, four years before Google Reader shut down, and has been "
                    "developed independently for over 17 years. It keeps Google Reader's River of News, "
                    "folders, keyboard shortcuts and shared stories, and adds intelligence training, Listen, "
                    "Ask AI, Story Clustering and native apps for iPhone, iPad, Mac and Android."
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
                    "NewsBlur is an independent business paid for by its readers, running since 2009, and "
                    "open source under the MIT license. Download your OPML file any time from Account or "
                    "Preferences, or run your own copy with Docker Compose."
                ),
            ),
            (
                _("Is NewsBlur free like Google Reader?"),
                _(
                    "NewsBlur has a free plan for up to 64 sites, and new accounts start with a 30 day "
                    "Premium trial. Paid plans are Premium at $36 a year for 1,024 sites, Premium Archive at "
                    "$99 a year for 4,096 sites and Premium Pro at $29 a month for 10,000 sites."
                ),
            ),
            (
                _("Can I use Google Reader's keyboard shortcuts in NewsBlur?"),
                _(
                    "Yes. Press ? on the web and pick the Google Reader preset, which brings back g then a "
                    "for everything, g then s for saved stories, g then h for the dashboard and u for the "
                    "sidebar. Changing keys and presets comes with Premium and up."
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
            "free plan. Premium is $36 a year against $70 for Feedbin."
        ),
        "image": "logo_newsblur_512.png",
        "faq": (
            (
                _("How do NewsBlur and Feedbin compare on price?"),
                _(
                    "NewsBlur has a free plan for 64 sites and a 30 day Premium trial, then Premium at $36 a "
                    "year for 1,024 sites, Premium Archive at $99 a year for 4,096 sites and Premium Pro at "
                    "$29 a month for 10,000 sites. Feedbin has no free plan and one plan at $70 a year."
                ),
            ),
            (
                _("Does NewsBlur support podcast playback like Feedbin?"),
                _(
                    "Yes. NewsBlur plays podcasts on every plan, in the same player as Listen, which reads "
                    "stories aloud on the web, Mobile Web, iPhone, iPad, Mac and Android with voice rotation "
                    "and over your music."
                ),
            ),
            (
                _("Do NewsBlur and Feedbin have their own apps?"),
                _(
                    "NewsBlur builds its own apps for iPhone, iPad, Mac and Android plus Mobile Web. Feedbin has "
                    "its own app for iPhone and iPad and relies on third-party apps for Mac and Android. Both "
                    "sync with Reeder, NetNewsWire, Unread and ReadKit."
                ),
            ),
            (
                _("How do I move my feeds from Feedbin to NewsBlur?"),
                _(
                    "Export your OPML file from Feedbin's Import & Export settings. In NewsBlur, open the "
                    "Manage menu, choose Import or upload sites and click Upload OPML File. Your sites and "
                    "folders come over, and NewsBlur emails you when the import finishes."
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
                    "Yes. Reeder, NetNewsWire, ReadKit, Unread and other apps sync with NewsBlur on every "
                    "plan, including Free. Add your NewsBlur account in the app and your sites, folders and "
                    "read stories stay in step with NewsBlur's apps."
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
                    "The Old Reader stays focused on a simple Google Reader style reader on the web. "
                    "NewsBlur keeps that fast, chronological reading and adds intelligence training, natural "
                    "language classifiers, Story Clustering, Ask AI, Listen and podcasts, Web Feeds, and its "
                    "own apps for iPhone, iPad, Mac and Android."
                ),
            ),
            (
                _("Does The Old Reader have official mobile or Mac apps?"),
                _(
                    "No. The Old Reader has no official native apps and works with third-party apps such as "
                    "Reeder. NewsBlur has its own apps for iPhone, iPad, Mac and Android plus Mobile Web, and "
                    "syncs with Reeder, NetNewsWire, Unread and ReadKit."
                ),
            ),
            (
                _("How do NewsBlur and The Old Reader compare on pricing?"),
                _(
                    "NewsBlur has a free plan for 64 sites and a 30 day Premium trial, then Premium at $36 a year "
                    "for 1,024 sites, Premium Archive at $99 a year for 4,096 sites and Premium Pro at $29 a month "
                    "for 10,000 sites. The Old Reader's free plan follows 100 feeds, and its Premium "
                    "plan follows 500, with no price listed on its site."
                ),
            ),
            (
                _("How do I move from The Old Reader to NewsBlur?"),
                _(
                    "Export your OPML file from The Old Reader's settings. In NewsBlur, open the Manage "
                    "menu, choose Import or upload sites and click Upload OPML File. Your sites and folders "
                    "come over, and NewsBlur emails you when the import finishes."
                ),
            ),
            (
                _("Can I follow friends and share stories on NewsBlur?"),
                _(
                    "Yes. Stories you share go on your blurblog, a public page with comments that friends "
                    "can follow, on every plan. Premium can make it private, and Disable Social turns "
                    "sharing off."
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
                    "NewsBlur is an open source RSS reader for following many sites, with intelligence "
                    "training, natural language classifiers, Story Clustering, Web Feeds, Listen and "
                    "podcasts. Readwise Reader is a proprietary read-later app centered on PDFs, EPUBs, deep "
                    "highlighting and Readwise review."
                ),
            ),
            (
                _("How do NewsBlur Web Feeds differ from Readwise Reader's URL saving?"),
                _(
                    "Readwise Reader clips and saves web pages one at a time. NewsBlur's Web Feeds find the "
                    "repeating story patterns on a site without RSS and turn it into a subscription that "
                    "keeps updating, on Premium Archive and Premium Pro."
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
                    "Yes. Triage your feeds in NewsBlur, then send saved or focused stories to Readwise with "
                    "IFTTT or Zapier, which work on every plan. On Premium and up, each saved story tag also "
                    "has its own RSS feed."
                ),
            ),
            (
                _("Does NewsBlur read PDFs and EPUBs?"),
                _(
                    "No. NewsBlur is built for feeds: RSS, Web Feeds, newsletters, Reddit, X, YouTube and "
                    "podcasts. If you mostly read PDFs and books, Readwise Reader handles those, and you can "
                    "still follow your sites in NewsBlur."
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
                    "NewsBlur at newsblur.com and Miniflux at miniflux.app both offer an official hosted "
                    "service beside self-hosting. NewsBlur also has a free plan and its own iPhone, iPad, "
                    "Mac and Android apps, Listen and AI tools."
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
                    "No. Sign up for NewsBlur at newsblur.com, free for up to 64 sites with a 30 day Premium "
                    "trial, and you still get the open source code, OPML export and the option to self-host "
                    "with Docker Compose."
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
                    "AI features on a self-hosted NewsBlur server run on your own API keys, with no credits "
                    "or usage billing. Natural language text and image classifiers, Ask AI, Daily Briefing, "
                    "Describe Feeds and Reorganize with AI call your provider directly. ASK_AI_MODELS and "
                    "BRIEFING_MODELS can also point at your own model, such as Ollama or any "
                    "OpenAI-compatible server."
                ),
            ),
            (
                _("How much RAM does self-hosting NewsBlur require compared to FreshRSS or Miniflux?"),
                _(
                    "NewsBlur runs a full stack of Django, Celery, Node.js, PostgreSQL, MongoDB, Redis and "
                    "Elasticsearch, and needs 2 to 4 GB of RAM. Miniflux, a Go binary with PostgreSQL at "
                    "about 128 MB, and FreshRSS, PHP with SQLite at about 256 MB, are much lighter."
                ),
            ),
            (
                _("How do I update a self-hosted NewsBlur?"),
                _(
                    "Run git pull in the repository, then make, which updates the containers and applies any "
                    "new database migrations. make log shows the web and Node logs if something looks wrong."
                ),
            ),
            (
                _("Can I move between newsblur.com and my own server?"),
                _(
                    "Yes. Download OPML from your Account on newsblur.com and upload it to your server under "
                    "Manage, Import or upload sites, Upload OPML File. The same file takes you back to the "
                    "hosted service."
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
                    "Yes. NewsBlur is free to download from the App Store for iPhone and iPad, and a free "
                    "account follows up to 64 sites. New accounts start with a 30 day Premium trial with no "
                    "credit card, and your plan applies on every device."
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
                    "Yes. Sign in with the same account on iPhone, iPad, the web, Mac and Android, and your "
                    "sites, folders, training, read and saved stories stay in sync. What you read or save "
                    "offline syncs when you reconnect."
                ),
            ),
            (
                _("Can I read RSS feeds offline on my iPhone?"),
                _(
                    "Yes. NewsBlur downloads stories, article text and images in the background, within the "
                    "Stories to store limit you set. Delete offline stories in Preferences frees the space."
                ),
            ),
            (
                _("What does NewsBlur look like on iPad?"),
                _(
                    "On iPad, NewsBlur puts your feeds, stories and the open story side by side in three "
                    "columns, and you can drag the divider to resize them. The story list can be a List, "
                    "Magazine or Grid."
                ),
            ),
            (
                _("Can I use another RSS app on iPhone with my NewsBlur account?"),
                _(
                    "Yes. Reeder, NetNewsWire, ReadKit, Unread, lire and Fiery Feeds sync with NewsBlur "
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
                    "Yes. NewsBlur for Mac is free on the Mac App Store, and a free account follows up to 64 "
                    "sites. New accounts start with a 30 day Premium trial with no credit card."
                ),
            ),
            (
                _("Does NewsBlur have a Mac widget?"),
                _(
                    "Yes. Add NewsBlur widgets to Notification Center or your desktop and give each its own "
                    "folder or site. Medium widgets show three stories and large widgets show six, minus "
                    "stories you trained away."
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
                    "Yes. Open a site, choose Site, Notifications from the menu bar, pick every unread story "
                    "or only Focus stories and turn on iOS, which covers the Mac app too. Notifications are "
                    "on Premium and up, and per-classifier notifications on Premium Archive and Premium Pro."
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
                    "Yes. NewsBlur is free on Google Play, and a free account follows up to 64 sites. New "
                    "accounts start with a 30 day Premium trial with no credit card, and you can subscribe "
                    "to Premium Archive or Premium Pro in the app."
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
                    "Yes. NewsBlur for Android loads your feeds and stories from its local cache, so they "
                    "show up right away even offline, and it syncs in the background."
                ),
            ),
            (
                _("Does NewsBlur work on Android tablets and foldables?"),
                _(
                    "Yes. On a tablet or an unfolded foldable, the story list and the open story sit side by "
                    "side in portrait and landscape, and your feeds slide in over them when you need them."
                ),
            ),
            (
                _("Does NewsBlur have a black theme for OLED screens?"),
                _(
                    "Yes. NewsBlur's Black theme uses true black backgrounds, made for OLED screens. You can "
                    "also read in Light, Warm or Gray, or set Auto to follow your phone."
                ),
            ),
            (
                _("Does the Android app sync with NewsBlur on the web and iPhone?"),
                _(
                    "Yes. Sign in with the same account and your sites, folders, training, read and saved "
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
                    "Readers pay for NewsBlur, with no ads. A free account follows up to 64 sites, and "
                    "Premium ($36 a year), Premium Archive ($99 a year) and Premium Pro ($29 a month) pay "
                    "for the servers."
                ),
            ),
            (
                _("Is NewsBlur still being developed?"),
                _(
                    "Yes. NewsBlur 18 came out for iPhone, iPad, Mac, Android and the web in December 2026 "
                    "with a redesigned reader, customizable feed and story styles, custom keyboard shortcuts, "
                    "Listen and AI briefings."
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
                    "Readers pay for NewsBlur, with no ads. Free accounts follow up to 64 sites, and Premium "
                    "is $36 a year, Premium Archive $99 a year and Premium Pro $29 a month."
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
