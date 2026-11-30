# DevSafar backend strings for owner review

| Focused lookup key | English | Hinglish |
| --- | --- | --- |
| `lookup.destination` | Which city should I check? | Kaunsi city check karun? |
| `lookup.route` | Which city are you leaving from, and where are you going? | Aap kahaan se kahaan jana chahte hain? |
| `lookup.transport_date` | What is your travel date? | Aap kis date ko jana chahte hain? |
| `lookup.return_date` | Share the route and both dates for the round-trip search. | Round-trip search ke liye route aur jaane-wapas aane ki dates bataiye. |
| `lookup.hotel_dates` | Which city and check-in and check-out dates should I use for the hotel search? | Hotel search ke liye city, check-in aur check-out dates bataiye. |
| `lookup.unavailable` | Price unavailable | Price abhi unavailable hai |
| `lookup.search_result` | search result | search mein mila |
| `lookup.previous` | last recorded price | aakhri recorded price |
| `lookup.estimate` | estimate | estimate |
| `lookup.booking_caveat` | Check the current price and availability with the provider before booking. | Booking se pehle current price aur availability provider par check karein. |
| `lookup.empty.transport` | I couldn’t find transport data for that route and date. | Is route aur date ke liye transport data nahi mila. |
| `lookup.empty.hotels` | I couldn’t find hotel data for that city and those dates. | Is city aur dates ke liye hotel data nahi mila. |
| `lookup.empty.weather` | I couldn’t get a forecast for that city and date. | Is city aur date ka forecast nahi mila. |
| `lookup.empty.attractions` | I couldn’t verify places to visit from the available sources. | Available sources se ghoomne ki places verify nahi ho paayin. |

This file mirrors every key in `backend/app/i18n/messages.py`. Parameters inside
`{braces}` are formatted by Python and must remain identical in both languages.
Hinglish output is intentionally Roman script.

| Key | English (`en`) | Roman Hinglish (`hinglish`) |
|---|---|---|
| `assistant.greeting` | Hi! Where would you like to go? I can help you compare routes or plan a trip. | Namaste! Aap kahan jana chahte hain? Main routes compare karne aur trip plan karne mein madad kar sakta hoon. |
| `assistant.check_in` | I'm doing well, thanks for asking! How are you? | Main theek hoon, shukriya! Aap kaise hain? |
| `assistant.thanks` | You're welcome! | Koi baat nahi! |
| `assistant.one_way` | Here are your one-way options from {origin} to {destination} on {date}. {cost_sentence} | {date} ko {origin} se {destination} jaane ke one-way options yahan hain. {cost_sentence} |
| `assistant.one_way_mode` | Here are the {mode} options from {origin} to {destination} on {date}. {cost_sentence} | {date} ko {origin} se {destination} ke {mode} options yahan hain. {cost_sentence} |
| `assistant.mode_focus` | Requested mode: {mode}. {summary} | Aapka chosen mode: {mode}. {summary} |
| `assistant.cost.budget_fit` | the estimate fits your budget | estimate aapke budget mein fit hai |
| `assistant.cost.budget_range` | only the lower end fits your budget | sirf lower estimate budget mein fit hai |
| `assistant.cost.budget_over` | even the lower estimate exceeds your budget | lower estimate bhi aapke budget se zyada hai |
| `assistant.budget_compare.fit` | Some trip estimates fit your ₹{budget} budget. Compare fares and how much is left after transport below. | Kuch trip estimates aapke ₹{budget} budget mein fit hain. Neeche fare aur safar ke baad bacha budget dekhein. |
| `assistant.budget_compare.possible` | Your ₹{budget} budget can work at the lower end of some estimates. Check the fare and other costs before booking. | Kuch options ka lower estimate ₹{budget} mein fit hai. Booking se pehle fare aur baaki kharche check karein. |
| `assistant.budget_compare.transport_only` | Some transport fares fit ₹{budget}. Check the amount left for food, local travel and any stay. | Kuch transport fares ₹{budget} mein fit hain. Khaane, local travel aur stay ke liye bachi rakam dekhein. |
| `assistant.budget_compare.check_options` | I couldn’t identify a trip that fits ₹{budget} from the available pricing. See which costs are above budget or still unknown. | Jo prices mile unse ₹{budget} mein fit trip identify nahi hua. Neeche dekhein kaunsa kharcha budget se upar hai aur kaunsa abhi unknown hai. |
| `assistant.summary` | Feasibility: {feasibility}. Main reason: {reason}. {cost_sentence} | Feasibility: {feasibility}. Main reason: {reason}. {cost_sentence} |
| `assistant.feasibility.yes` | yes | haan |
| `assistant.feasibility.no` | no | nahi |
| `assistant.feasibility.unknown` | unknown | abhi clear nahi |
| `assistant.reason.clarification` | critical trip details are missing | zaroori trip details missing hain |
| `assistant.reason.blocked` | a current constraint is blocking the plan | abhi ek constraint plan ko block kar raha hai |
| `assistant.reason.incomplete` | provider-backed timing or pricing is incomplete | provider-backed timing ya pricing abhi incomplete hai |
| `assistant.reason.verified` | the verified schedule meets the current deadline and known constraints | verified schedule current deadline aur known constraints ko meet karta hai |
| `assistant.cost.suggested_range` | Suggested estimate range is {estimate_range}. | Suggested estimate range {estimate_range} hai. |
| `assistant.cost.range_with_budget` | Estimated range is {estimate_range} against a budget of INR {budget}. | Estimated range {estimate_range} hai, budget INR {budget} ke against. |
| `assistant.cost.unavailable` | Cost estimate is unavailable until route pricing is known. | Route pricing milne tak cost estimate available nahi hai. |
| `assistant.cost.known_no_budget` | Known cost is INR {known_cost}; no budget was specified. | Known cost INR {known_cost} hai; budget specify nahi kiya gaya. |
| `assistant.cost.known_with_budget` | Known cost is INR {known_cost} against a budget of INR {budget}. | Known cost INR {known_cost} hai, budget INR {budget} ke against. |
| `clarification.origin` | Which city are you starting from? | Aap kis city se start kar rahe hain? |
| `clarification.destination` | Which destination do you want to visit? | Aap kis destination par jana chahte hain? |
| `clarification.invalid_origin` | Please provide a valid starting city. | Please valid starting city batayein. |
| `clarification.invalid_destination` | Please provide a valid destination. | Please valid destination batayein. |
| `clarification.identical_places` | Origin and destination are the same. Which destination should I use? | Origin aur destination same hain. Kaunsa destination use karun? |
| `assumption.start_date` | Start date not specified or invalid; using {date} (7 days from today). | Start date missing ya invalid thi; {date} use kar raha hoon (aaj se 7 din baad). |
| `assumption.round_trip_length` | Round-trip length not specified; using 3 days. | Round-trip length specify nahi thi; 3 din use kar raha hoon. |
| `assumption.travelers` | Travelers not specified; assuming 1. | Travelers specify nahi the; 1 assume kar raha hoon. |
| `assumption.budget` | Budget not specified; showing a suggested estimate range. | Budget specify nahi tha; suggested estimate range dikha raha hoon. |
| `assumption.return_time` | Return time not specified; assuming 23:59 Asia/Kolkata. | Return time specify nahi tha; 23:59 Asia/Kolkata assume kar raha hoon. |
| `assumption.trip_type.default_one_way` | No return signal was given; treating this as a one-way trip. | Return ka signal nahi mila; is trip ko one-way maan raha hoon. |
| `assumption.trip_type.one_way` | The request explicitly says this is a one-way trip. | Request mein clearly one-way trip bola gaya hai. |
| `assumption.trip_type.round_trip` | A return signal was provided; treating this as a round trip. | Return ka signal mila; is trip ko round trip maan raha hoon. |
| `followup.origin` | Tell me your starting city | Starting city batayein |
| `followup.destination` | Tell me your destination | Destination batayein |
| `followup.dates` | Tell me your exact dates | Exact dates batayein |
| `followup.budget` | Add a budget | Budget add karein |
| `followup.mode` | Prefer Train or Flight? | Train ya Flight prefer karenge? |
| `followup.round_trip` | Tell me your return date for a round trip | Round trip chahiye to return date batao |
| `followup.one_way` | Switch to a one-way trip | One-way trip par switch karein |
| `notice.hotel_nights_required` | Tell me the number of nights to calculate a hotel total; per-night tiers are shown for now. | Hotel total calculate karne ke liye nights batao; abhi per-night tiers dikh rahe hain. |
| `notice.rough_estimate` | Feasibility is based on rough estimates; verify timetables. | Feasibility rough estimates par based hai; timetables verify karein. |
| `notice.availability` | Search listings do not confirm availability. | Search listings availability confirm nahi karti hain. |
| `notice.traffic` | OSRM durations exclude traffic, so real travel time may be longer. | OSRM duration mein traffic include nahi hai, isliye actual travel time zyada ho sakta hai. |
| `notice.road_cost` | Road cost assumes a private car at INR {rate} per km; adjust FUEL_COST_PER_KM. | Road cost private car ke liye INR {rate} per km assume karta hai; FUEL_COST_PER_KM adjust karein. |
| `notice.road_overnight_stop` | Road leg {origin} to {destination} needs {stops} overnight rest stop(s) under the {daily_hours}-hour daily driving budget and {latest_arrival_hour}:00 latest-arrival rule. | Road leg {origin} se {destination} ke liye {daily_hours}-hour daily driving budget aur {latest_arrival_hour}:00 latest-arrival rule ke under {stops} overnight rest stop(s) chahiye. |
| `notice.road_late_arrival` | Road leg {origin} to {destination} has an unavoidable arrival after {latest_arrival_hour}:00; verify a safer stopping point. | Road leg {origin} se {destination} mein {latest_arrival_hour}:00 ke baad arrival avoid nahi ho rahi; safer stopping point verify karein. |
| `notice.schedule_shifted` | Schedule start shifted from {default_departure} to {actual_departure}; this adds {added_hours} hours to the return arrival. | Schedule start {default_departure} se {actual_departure} shift hua; return arrival mein {added_hours} hours add hue. |
| `notice.live_search_quota` | Live fare search budget reached; showing previous or estimated values. | Live fare search budget poora ho gaya; previous ya estimated values dikha raha hoon. |
| `notice.attraction_search_quota` | Attraction research is temporarily limited by the Tavily daily budget. | Tavily daily budget ki wajah se Attraction research temporarily limited hai. |
| `notice.attraction_extraction_quota` | Attraction extraction is temporarily limited by the Groq daily budget. | Groq daily budget ki wajah se Attraction extraction temporarily limited hai. |
| `notice.no_estimable_mode` | No mode has enough distance data for a recommendation. | Recommendation ke liye kisi mode ka distance data enough nahi hai. |
| `notice.provider_data_invalid` | Provider data failed a safety validation and was not used as a live quote. | Provider data safety validation pass nahi kar saka, isliye live quote ke roop mein use nahi hua. |
| `notice.planning_caveat` | Some planning details need verification before booking. | Booking se pehle kuch planning details verify karni hain. |
| `notice.no_deadline` | No return deadline given; feasibility not evaluated | Return deadline nahi diya; feasibility evaluate nahi ki gayi |
| `notice.unknown_prices` | Some prices are unknown and must be verified before booking. | Kuch prices unknown hain; booking se pehle verify karein. |
| `notice.deadline_missed` | The computed return arrival misses the required return deadline. | Computed return arrival required return deadline miss karti hai. |
| `notice.budget_exceeded` | The known or estimated minimum exceeds the requested budget. | Known ya estimated minimum requested budget se zyada hai. |
| `notice.infeasible` | The current plan is infeasible under the known constraints. | Current plan known constraints ke under feasible nahi hai. |
| `notice.requested_mode_unavailable` | A complete estimate for {mode} is unavailable. Check the listed routes and connections. | {mode} ka complete estimate available nahi hai. Listed routes aur connections check karein. |
| `notice.train_numbers_needed` | A verified train fare endpoint is unavailable; train prices remain formula estimates. | Verified train fare endpoint available nahi hai; train prices formula estimates hi hain. |
| `notice.weather_too_far` | Forecast not available that far ahead. | Itni door ki date ka forecast available nahi hai. |
| `notice.weather_stale` | Showing a recent current-conditions snapshot, not a forecast. | Recent current-conditions snapshot dikha raha hoon, forecast nahi. |
| `notice.unofficial_bus_source` | Bus results use an unofficial scraped listing; verify with the operator. | Bus results unofficial scraped listing se hain; operator ke saath verify karein. |
| `recommendation.no_estimable_mode` | No mode has enough distance data for a recommendation. | Recommendation ke liye kisi mode ka distance data enough nahi hai. |
| `recommendation.budget_fit` | This mode's estimated trip range fits the budget. | Is mode ka estimated trip range budget mein fit hai. |
| `recommendation.budget_range` | Only the lower end of this estimate fits the budget. | Is estimate ka sirf lower end budget mein fit hai. |
| `recommendation.budget_over` | The lowest eligible estimate is above the budget. | Sabse kam eligible estimate bhi budget se zyada hai. |
| `recommendation.deadline_cheapest` | Cheapest estimated mode that meets the return deadline. | Return deadline meet karne wala sabse sasta estimated mode. |
| `recommendation.deadline_fastest` | Fastest estimated mode that meets the return deadline. | Return deadline meet karne wala sabse fast estimated mode. |
| `recommendation.no_deadline_cheapest` | Cheapest estimated mode; no return deadline was provided. | Sabse sasta estimated mode; return deadline nahi diya gaya. |
| `recommendation.no_deadline_fastest` | Fastest estimated mode; no return deadline was provided. | Sabse fast estimated mode; return deadline nahi diya gaya. |
| `recommendation.deadline_missed` | No estimated mode meets the deadline; fastest estimate selected. | Koi estimated mode deadline meet nahi karta; fastest estimate select kiya hai. |
| `alternative.travel` | Other ways to travel: compare the Train, Bus, Flight, and road options shown. | Travel ke aur options: dikhaye gaye Train, Bus, Flight aur road options compare karein. |
| `price.rough_planning_range` | rough planning range; formula estimate, not a fare quote; rates are configurable | rough planning range; yeh fare quote nahi hai; rates configurable hain |
| `price.search_result` | search result, not a confirmed booking | search result hai, confirmed booking nahi |
| `price.cached_search_result` | Cached search result; search result, not a confirmed booking | Cached search result; yeh confirmed booking nahi hai |
| `price.hotel_listing` | Listed hotel search range; search result, not a confirmed booking | Listed hotel search range; yeh confirmed booking nahi hai |
| `price.road_distance_unavailable` | road distance is unavailable; rates are configurable estimates | road distance available nahi hai; rates configurable estimates hain |
| `price.station_check` | {estimate_note}; check station availability | {estimate_note}; station availability check karein |
| `price.airport_check` | nearest airport must be checked; rates are configurable estimates | nearest airport check karna hoga; rates configurable estimates hain |
| `price.mapped_airports` | {estimate_note}; mapped airports {airports} | {estimate_note}; mapped airports {airports} |
| `price.inputs_unavailable` | estimate inputs are unavailable | estimate inputs available nahi hain |
| `price.trip_components` | transport plus hotel, food, and local transport; {estimate_note} | transport plus hotel, food aur local transport; {estimate_note} |
| `price.hotel_tier_name` | {tier} tier estimate in {destination} (no availability claim) | {destination} mein {tier} tier estimate (availability claim nahi) |
| `price.no_matching_service` | No matching service for the searched date | Searched date ke liye matching service nahi mili |
| `price.no_matching_property` | No matching property in search results | Search results mein matching property nahi mili |
| `price.tax_fee_caveat` | may exclude taxes and fees | taxes aur fees exclude ho sakte hain |
| `price.previous_comparable` | Previous comparable quote from {observed_at} | {observed_at} ka previous comparable quote |
| `price.historical_median` | Median of comparable historical provider search results | Comparable historical provider search results ka median |
| `price.no_usable_value` | No live result, comparable history, or usable formula estimate | Live result, comparable history ya usable formula estimate nahi mila |
| `price.per_leg_total` | Planning total assembled from per-leg prices; not a confirmed booking | Planning total per-leg prices se bana hai; confirmed booking nahi hai |
| `price.mixed_total` | Mixed planning total; provider search results are not confirmed bookings | Mixed planning total; provider search results confirmed bookings nahi hain |
| `price.provider_transport_total` | Provider search results summed for planning; not a confirmed booking | Provider search results planning ke liye sum kiye gaye hain; confirmed booking nahi hai |
| `price.provider_hotel_total` | Listed hotel search range; not a confirmed booking | Listed hotel search range; confirmed booking nahi hai |
| `price.train_calculated` | Calculated formula fare; availability not checked | Calculated formula fare; availability check nahi hui |
| `price.bus_unofficial` | Unofficial source (scraped listing); search result, not a confirmed booking | Unofficial source (scraped listing); confirmed booking nahi hai |
| `weather.summary` | {condition}; {minimum}–{maximum}°C | {condition}; {minimum}–{maximum}°C |
| `weather.unavailable` | Weather forecast unavailable | Weather forecast available nahi hai |
| `weather.condition.clear` | Clear | Clear |
| `weather.condition.cloudy` | Cloudy | Cloudy |
| `weather.condition.rain` | Rain likely | Rain likely |
| `weather.condition.snow` | Snow likely | Snow likely |
| `weather.condition.storm` | Storm possible | Storm possible |
| `weather.condition.variable` | Variable conditions | Variable conditions |
| `booking.opening_provider` | Opening a provider page is not a confirmed booking. | Provider page kholna confirmed booking nahi hai. |
| `booking.flight_caveat` | Flights may require the nearest airport; verify availability for this city. | Flight ke liye nearest airport chahiye ho sakta hai; is city ki availability verify karein. |
| `booking.search_irctc` | Search trains on IRCTC | IRCTC par Train search karein |
| `booking.search_provider` | Search on {provider} | {provider} par search karein |
| `booking.search_makemytrip_train` | Search trains on MakeMyTrip | MakeMyTrip par Train search karein |
| `booking.search_redbus` | Search buses on redBus | redBus par Bus search karein |
| `booking.search_makemytrip_flight` | Search flights on MakeMyTrip | MakeMyTrip par Flight search karein |
| `booking.search_google_flights` | Search flights on Google Flights | Google Flights par Flight search karein |
| `booking.search_booking_hotels` | Search hotels on Booking.com main search page | Booking.com main search page par hotels search karein |
| `data_source.reason.ok` | Source completed normally. | Source normal tarah se complete hua. |
| `data_source.reason.not_enabled` | Source is not enabled. | Source enabled nahi hai. |
| `data_source.reason.quota_exhausted` | Source quota is exhausted. | Source quota exhaust ho gaya hai. |
| `data_source.reason.timeout` | Source timed out. | Source timeout ho gaya. |
| `data_source.reason.provider_error` | Source provider returned an error. | Source provider ne error return kiya. |
| `data_source.reason.auth_failed` | Source authentication failed. | Source authentication fail hui. |
| `data_source.reason.no_results` | Source returned no matching results. | Source se matching results nahi mile. |
| `data_source.reason.no_document_for_destination` | No destination document was found. | Destination ke liye document nahi mila. |
| `data_source.reason.circuit_open` | Source circuit is temporarily open. | Source circuit temporarily open hai. |
| `failure.planning_timeout` | Trip planning timed out. Please try again. | Trip planning timeout ho gaya. Please dobara try karein. |
| `failure.planning_capacity` | Trip planning capacity is unavailable right now. Please try later. | Trip planning capacity abhi available nahi hai. Please baad mein try karein. |
| `failure.planning_unavailable` | Trip planning is temporarily unavailable. Please try again. | Trip planning temporarily unavailable hai. Please dobara try karein. |
