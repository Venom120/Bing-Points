"""Code shared by both browser engines."""

# Bing gives 3 points per search in India, capped at 60 per day, so 20 searches
# exhaust the daily search points. Extra searches cannot earn anything.
MAX_SEARCHES = 20

# Seconds to stay on a search results page before moving to the next search.
DEFAULT_PAGE_WAIT = 4

# The first few search result pages are scrolled a little, since Bing only
# credits searches that show some reader interaction.
SCROLL_PAGES = 2
SCROLL_PIXELS = (300, 500)
