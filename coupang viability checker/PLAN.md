[2026-02-21]
I need a scraper and a visualization

first I need to go to this website: 
"https://datalab.naver.com/shoppingInsight/sCategory.naver"
click "분야" -> "농산물" -> "과일" and get the top 500 "과일 인기검색어" that appears in the website. 
IDK how you can do this, but feel free to do whatever is necessary to scrape it. 
Now within the top 300, I want you to use chrome's incognito mode or some other incognito mode to access the website
"https://www.coupang.com/?src=1042016&spec=10304901&addtag=900&ctag=HOME&lptag=coupang&itime=20260103161751&pageType=HOME&pageValue=HOME&wPcid=17560231485093506598587&wRef=www.google.com&wTime=20260103161751&redirect=landing&gclid=EAIaIQobChMI0N6P_enukQMVyJqmAx0KoACPEAAYASAAEgJim_D_BwE&mcid=e829909b00854153ab6deff8de933418&campaignid=21038215856&adgroupid=156384744382&network=g"

and search for each term, search the term, and in the first page, I need you to scrape the data for each products listed.
These data will be used to score the competitiveness of the market in the first page (we scrape only the first page).
The columns that are a must are, for each product, 1. # of reviews, 2. the overall review score, 3. the title of the product 4. and if you click on each product it displays "한달간 XXX명 이상 구매했어요" right next to the review whenever the product is sold with a high number, we need a 4.1 column that is a binary 1 or 0 that indicates whether if each products have this + 4.2 what the number XXX is 

Although my final plan is to come up with an algorithm (probably using data science techniques) to score competitiveness. I think it is good to first to make sure you have actually safely scraped the results. 

Using incognito mode for coupang scraping (or anything like incognito) is very very important to get the competitiveness correct. 

Since I am not an engineer I don't know how to write a test code but I wouldn't mind you writing a test code to make sure that this is working. Also try it small, maybe the top 10 keywords in naver and test it and if it works expand on it. 

[2026-02-22]
Since the scraping is doing pretty well. I want to add a new functionality.
One of the pivotal factors of whether I can list my product on coupang and get a decent amount of sells is to find out whether in the 
first page there are product listings from the same product list. 
For example: 
"
Product 1 has 2 listings 
listing 1:
[타임특가] 고당도 정품 꿀 하우스수박, 1박스, 5kg 미만 (정품)
listing 2:
[타임특가] 고당도 정품 꿀 하우스수박, 1박스, 6kg 미만 (정품)

Product 2 has 2 listings
listing 1:
[오픈초특가]산지직송 16brix 초고당도 제주 레드향 로얄과 판매 과즙팡팡 초신선 수확직후 신선함 그대로 제주농장 직송, 1박스, 제주 레드향 로얄과2kg
listing 2: 
[오픈초특가]산지직송 16brix 초고당도 제주 레드향 로얄과 판매 과즙팡팡 초신선 수확직후 신선함 그대로 제주농장 직송, 1박스, 제주 레드향 로얄과3kg
" 
As you can see there is a pattern where the title is the exact same until the first ","
Since we only scrape the first page for each keyword,
We just need to create a column called "duplicate_listings" (feel free to come up with a new term) and whenever the tite matches before the first commna we set it = 1, if not it is = 0. 
No need to remove the duplicate listings though in the data since we can tally it up later. 



