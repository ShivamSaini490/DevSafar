import re
from string import Formatter
from typing import Literal

Language = Literal["en", "hinglish"]
NoticeSeverity = Literal["blocking", "assumption", "info", "alternative"]
NoticeCode = Literal[
    "missing_origin",
    "missing_destination",
    "invalid_origin",
    "invalid_destination",
    "identical_places",
    "default_start_date",
    "default_round_trip_length",
    "default_travelers",
    "budget_not_provided",
    "return_time_defaulted",
    "trip_type_default_one_way",
    "trip_type_one_way",
    "trip_type_round_trip",
    "hotel_nights_required",
    "rough_estimate",
    "availability_caveat",
    "traffic_caveat",
    "road_cost_caveat",
    "road_overnight_stop",
    "road_late_arrival",
    "schedule_shifted",
    "live_search_quota",
    "attraction_search_quota",
    "attraction_extraction_quota",
    "no_estimable_mode",
    "provider_data_invalid",
    "planning_caveat",
    "no_return_deadline",
    "unknown_prices",
    "deadline_missed",
    "budget_exceeded",
    "infeasible",
    "requested_mode_unavailable",
    "train_numbers_needed",
    "weather_too_far",
    "weather_stale",
    "unofficial_bus_source",
    "other_travel_option",
]

MESSAGES: dict[str, dict[Language, str]] = {
    "lookup.destination": {
        "en": "Which city should I check?",
        "hinglish": "Kaunsi city check karun?",
    },
    "lookup.route": {
        "en": "Which city are you leaving from, and where are you going?",
        "hinglish": "Aap kahaan se kahaan jana chahte hain?",
    },
    "lookup.transport_date": {
        "en": "What is your travel date?",
        "hinglish": "Aap kis date ko jana chahte hain?",
    },
    "lookup.return_date": {
        "en": "Share the route and both dates for the round-trip search.",
        "hinglish": "Round-trip search ke liye route aur jaane-wapas aane ki dates bataiye.",
    },
    "lookup.hotel_dates": {
        "en": "Which city and check-in and check-out dates should I use for the hotel search?",
        "hinglish": "Hotel search ke liye city, check-in aur check-out dates bataiye.",
    },
    "lookup.unavailable": {"en": "Price unavailable", "hinglish": "Price abhi unavailable hai"},
    "lookup.search_result": {"en": "search result", "hinglish": "search mein mila"},
    "lookup.previous": {"en": "last recorded price", "hinglish": "aakhri recorded price"},
    "lookup.estimate": {"en": "estimate", "hinglish": "estimate"},
    "lookup.booking_caveat": {
        "en": "Check the current price and availability with the provider before booking.",
        "hinglish": "Booking se pehle current price aur availability provider par check karein.",
    },
    "lookup.empty.transport": {
        "en": "I couldn’t find transport data for that route and date.",
        "hinglish": "Is route aur date ke liye transport data nahi mila.",
    },
    "lookup.empty.hotels": {
        "en": "I couldn’t find hotel data for that city and those dates.",
        "hinglish": "Is city aur dates ke liye hotel data nahi mila.",
    },
    "lookup.empty.weather": {
        "en": "I couldn’t get a forecast for that city and date.",
        "hinglish": "Is city aur date ka forecast nahi mila.",
    },
    "lookup.empty.attractions": {
        "en": "I couldn’t verify places to visit from the available sources.",
        "hinglish": "Available sources se ghoomne ki places verify nahi ho paayin.",
    },
    "assistant.greeting": {
        "en": "Hi! Where would you like to go? I can help you compare routes or plan a trip.",
        "hinglish": "Namaste! Aap kahan jana chahte hain? Main routes compare karne aur trip plan karne mein madad kar sakta hoon.",
    },
    "assistant.check_in": {
        "en": "I'm doing well, thanks for asking! How are you?",
        "hinglish": "Main theek hoon, shukriya! Aap kaise hain?",
    },
    "assistant.thanks": {
        "en": "You're welcome!",
        "hinglish": "Koi baat nahi!",
    },
    "assistant.one_way": {
        "en": "Here are your one-way options from {origin} to {destination} on {date}. {cost_sentence}",
        "hinglish": "{date} ko {origin} se {destination} jaane ke one-way options yahan hain. {cost_sentence}",
    },
    "assistant.one_way_mode": {
        "en": "Here are the {mode} options from {origin} to {destination} on {date}. {cost_sentence}",
        "hinglish": "{date} ko {origin} se {destination} ke {mode} options yahan hain. {cost_sentence}",
    },
    "assistant.mode_focus": {
        "en": "Requested mode: {mode}. {summary}",
        "hinglish": "Aapka chosen mode: {mode}. {summary}",
    },
    "assistant.cost.budget_fit": {
        "en": "the estimate fits your budget",
        "hinglish": "estimate aapke budget mein fit hai",
    },
    "assistant.cost.budget_range": {
        "en": "only the lower end fits your budget",
        "hinglish": "sirf lower estimate budget mein fit hai",
    },
    "assistant.cost.budget_over": {
        "en": "even the lower estimate exceeds your budget",
        "hinglish": "lower estimate bhi aapke budget se zyada hai",
    },
    "assistant.budget_compare.fit": {
        "en": "Some trip estimates fit your ₹{budget} budget. Compare fares and how much is left after transport below.",
        "hinglish": "Kuch trip estimates aapke ₹{budget} budget mein fit hain. Neeche fare aur safar ke baad bacha budget dekhein.",
    },
    "assistant.budget_compare.possible": {
        "en": "Your ₹{budget} budget can work at the lower end of some estimates. Check the fare and other costs before booking.",
        "hinglish": "Kuch options ka lower estimate ₹{budget} mein fit hai. Booking se pehle fare aur baaki kharche check karein.",
    },
    "assistant.budget_compare.transport_only": {
        "en": "Some transport fares fit ₹{budget}. Check the amount left for food, local travel and any stay.",
        "hinglish": "Kuch transport fares ₹{budget} mein fit hain. Khaane, local travel aur stay ke liye bachi rakam dekhein.",
    },
    "assistant.budget_compare.check_options": {
        "en": "I couldn’t identify a trip that fits ₹{budget} from the available pricing. See which costs are above budget or still unknown.",
        "hinglish": "Jo prices mile unse ₹{budget} mein fit trip identify nahi hua. Neeche dekhein kaunsa kharcha budget se upar hai aur kaunsa abhi unknown hai.",
    },
    "assistant.summary": {
        "en": "Feasibility: {feasibility}. Main reason: {reason}. {cost_sentence}",
        "hinglish": "Feasibility: {feasibility}. Main reason: {reason}. {cost_sentence}",
    },
    "assistant.feasibility.yes": {"en": "yes", "hinglish": "haan"},
    "assistant.feasibility.no": {"en": "no", "hinglish": "nahi"},
    "assistant.feasibility.unknown": {"en": "unknown", "hinglish": "abhi clear nahi"},
    "assistant.reason.clarification": {
        "en": "critical trip details are missing",
        "hinglish": "zaroori trip details missing hain",
    },
    "assistant.reason.blocked": {
        "en": "a current constraint is blocking the plan",
        "hinglish": "abhi ek constraint plan ko block kar raha hai",
    },
    "assistant.reason.incomplete": {
        "en": "provider-backed timing or pricing is incomplete",
        "hinglish": "provider-backed timing ya pricing abhi incomplete hai",
    },
    "assistant.reason.verified": {
        "en": "the verified schedule meets the current deadline and known constraints",
        "hinglish": "verified schedule current deadline aur known constraints ko meet karta hai",
    },
    "assistant.cost.suggested_range": {
        "en": "Suggested estimate range is {estimate_range}.",
        "hinglish": "Suggested estimate range {estimate_range} hai.",
    },
    "assistant.cost.range_with_budget": {
        "en": "Estimated range is {estimate_range} against a budget of INR {budget}.",
        "hinglish": "Estimated range {estimate_range} hai, budget INR {budget} ke against.",
    },
    "assistant.cost.unavailable": {
        "en": "Cost estimate is unavailable until route pricing is known.",
        "hinglish": "Route pricing milne tak cost estimate available nahi hai.",
    },
    "assistant.cost.known_no_budget": {
        "en": "Known cost is INR {known_cost}; no budget was specified.",
        "hinglish": "Known cost INR {known_cost} hai; budget specify nahi kiya gaya.",
    },
    "assistant.cost.known_with_budget": {
        "en": "Known cost is INR {known_cost} against a budget of INR {budget}.",
        "hinglish": "Known cost INR {known_cost} hai, budget INR {budget} ke against.",
    },
    "clarification.origin": {
        "en": "Which city are you starting from?",
        "hinglish": "Aap kis city se start kar rahe hain?",
    },
    "clarification.destination": {
        "en": "Which destination do you want to visit?",
        "hinglish": "Aap kis destination par jana chahte hain?",
    },
    "clarification.invalid_origin": {
        "en": "Please provide a valid starting city.",
        "hinglish": "Please valid starting city batayein.",
    },
    "clarification.invalid_destination": {
        "en": "Please provide a valid destination.",
        "hinglish": "Please valid destination batayein.",
    },
    "clarification.identical_places": {
        "en": "Origin and destination are the same. Which destination should I use?",
        "hinglish": "Origin aur destination same hain. Kaunsa destination use karun?",
    },
    "assumption.start_date": {
        "en": "Start date not specified or invalid; using {date} (7 days from today).",
        "hinglish": "Start date missing ya invalid thi; {date} use kar raha hoon (aaj se 7 din baad).",
    },
    "assumption.round_trip_length": {
        "en": "Round-trip length not specified; using 3 days.",
        "hinglish": "Round-trip length specify nahi thi; 3 din use kar raha hoon.",
    },
    "assumption.travelers": {
        "en": "Travelers not specified; assuming 1.",
        "hinglish": "Travelers specify nahi the; 1 assume kar raha hoon.",
    },
    "assumption.budget": {
        "en": "Budget not specified; showing a suggested estimate range.",
        "hinglish": "Budget specify nahi tha; suggested estimate range dikha raha hoon.",
    },
    "assumption.return_time": {
        "en": "Return time not specified; assuming 23:59 Asia/Kolkata.",
        "hinglish": "Return time specify nahi tha; 23:59 Asia/Kolkata assume kar raha hoon.",
    },
    "assumption.trip_type.default_one_way": {
        "en": "No return signal was given; treating this as a one-way trip.",
        "hinglish": "Return ka signal nahi mila; is trip ko one-way maan raha hoon.",
    },
    "assumption.trip_type.one_way": {
        "en": "The request explicitly says this is a one-way trip.",
        "hinglish": "Request mein clearly one-way trip bola gaya hai.",
    },
    "assumption.trip_type.round_trip": {
        "en": "A return signal was provided; treating this as a round trip.",
        "hinglish": "Return ka signal mila; is trip ko round trip maan raha hoon.",
    },
    "followup.origin": {"en": "Tell me your starting city", "hinglish": "Starting city batayein"},
    "followup.destination": {"en": "Tell me your destination", "hinglish": "Destination batayein"},
    "followup.dates": {"en": "Tell me your exact dates", "hinglish": "Exact dates batayein"},
    "followup.budget": {"en": "Add a budget", "hinglish": "Budget add karein"},
    "followup.mode": {
        "en": "Prefer Train or Flight?",
        "hinglish": "Train ya Flight prefer karenge?",
    },
    "followup.round_trip": {
        "en": "Tell me your return date for a round trip",
        "hinglish": "Round trip chahiye to return date batao",
    },
    "followup.one_way": {
        "en": "Switch to a one-way trip",
        "hinglish": "One-way trip par switch karein",
    },
    "notice.hotel_nights_required": {
        "en": "Tell me the number of nights to calculate a hotel total; per-night tiers are shown for now.",
        "hinglish": "Hotel total calculate karne ke liye nights batao; abhi per-night tiers dikh rahe hain.",
    },
    "notice.rough_estimate": {
        "en": "Feasibility is based on rough estimates; verify timetables.",
        "hinglish": "Feasibility rough estimates par based hai; timetables verify karein.",
    },
    "notice.availability": {
        "en": "Search listings do not confirm availability.",
        "hinglish": "Search listings availability confirm nahi karti hain.",
    },
    "notice.traffic": {
        "en": "OSRM durations exclude traffic, so real travel time may be longer.",
        "hinglish": "OSRM duration mein traffic include nahi hai, isliye actual travel time zyada ho sakta hai.",
    },
    "notice.road_cost": {
        "en": "Road cost assumes a private car at INR {rate} per km; adjust FUEL_COST_PER_KM.",
        "hinglish": "Road cost private car ke liye INR {rate} per km assume karta hai; FUEL_COST_PER_KM adjust karein.",
    },
    "notice.road_overnight_stop": {
        "en": "Road leg {origin} to {destination} needs {stops} overnight rest stop(s) under the {daily_hours}-hour daily driving budget and {latest_arrival_hour}:00 latest-arrival rule.",
        "hinglish": "Road leg {origin} se {destination} ke liye {daily_hours}-hour daily driving budget aur {latest_arrival_hour}:00 latest-arrival rule ke under {stops} overnight rest stop(s) chahiye.",
    },
    "notice.road_late_arrival": {
        "en": "Road leg {origin} to {destination} has an unavoidable arrival after {latest_arrival_hour}:00; verify a safer stopping point.",
        "hinglish": "Road leg {origin} se {destination} mein {latest_arrival_hour}:00 ke baad arrival avoid nahi ho rahi; safer stopping point verify karein.",
    },
    "notice.schedule_shifted": {
        "en": "Schedule start shifted from {default_departure} to {actual_departure}; this adds {added_hours} hours to the return arrival.",
        "hinglish": "Schedule start {default_departure} se {actual_departure} shift hua; return arrival mein {added_hours} hours add hue.",
    },
    "notice.live_search_quota": {
        "en": "Live fare search budget reached; showing previous or estimated values.",
        "hinglish": "Live fare search budget poora ho gaya; previous ya estimated values dikha raha hoon.",
    },
    "notice.attraction_search_quota": {
        "en": "Attraction research is temporarily limited by the Tavily daily budget.",
        "hinglish": "Tavily daily budget ki wajah se Attraction research temporarily limited hai.",
    },
    "notice.attraction_extraction_quota": {
        "en": "Attraction extraction is temporarily limited by the Groq daily budget.",
        "hinglish": "Groq daily budget ki wajah se Attraction extraction temporarily limited hai.",
    },
    "notice.no_estimable_mode": {
        "en": "No mode has enough distance data for a recommendation.",
        "hinglish": "Recommendation ke liye kisi mode ka distance data enough nahi hai.",
    },
    "notice.provider_data_invalid": {
        "en": "Provider data failed a safety validation and was not used as a live quote.",
        "hinglish": "Provider data safety validation pass nahi kar saka, isliye live quote ke roop mein use nahi hua.",
    },
    "notice.planning_caveat": {
        "en": "Some planning details need verification before booking.",
        "hinglish": "Booking se pehle kuch planning details verify karni hain.",
    },
    "notice.no_deadline": {
        "en": "No return deadline given; feasibility not evaluated",
        "hinglish": "Return deadline nahi diya; feasibility evaluate nahi ki gayi",
    },
    "notice.unknown_prices": {
        "en": "Some prices are unknown and must be verified before booking.",
        "hinglish": "Kuch prices unknown hain; booking se pehle verify karein.",
    },
    "notice.deadline_missed": {
        "en": "The computed return arrival misses the required return deadline.",
        "hinglish": "Computed return arrival required return deadline miss karti hai.",
    },
    "notice.budget_exceeded": {
        "en": "The known or estimated minimum exceeds the requested budget.",
        "hinglish": "Known ya estimated minimum requested budget se zyada hai.",
    },
    "notice.infeasible": {
        "en": "The current plan is infeasible under the known constraints.",
        "hinglish": "Current plan known constraints ke under feasible nahi hai.",
    },
    "notice.requested_mode_unavailable": {
        "en": "A complete estimate for {mode} is unavailable. Check the listed routes and connections.",
        "hinglish": "{mode} ka complete estimate available nahi hai. Listed routes aur connections check karein.",
    },
    "notice.train_numbers_needed": {
        "en": "A verified train fare endpoint is unavailable; train prices remain formula estimates.",
        "hinglish": "Verified train fare endpoint available nahi hai; train prices formula estimates hi hain.",
    },
    "notice.weather_too_far": {
        "en": "Forecast not available that far ahead.",
        "hinglish": "Itni door ki date ka forecast available nahi hai.",
    },
    "notice.weather_stale": {
        "en": "Showing a recent current-conditions snapshot, not a forecast.",
        "hinglish": "Recent current-conditions snapshot dikha raha hoon, forecast nahi.",
    },
    "notice.unofficial_bus_source": {
        "en": "Bus results use an unofficial scraped listing; verify with the operator.",
        "hinglish": "Bus results unofficial scraped listing se hain; operator ke saath verify karein.",
    },
    "recommendation.no_estimable_mode": {
        "en": "No mode has enough distance data for a recommendation.",
        "hinglish": "Recommendation ke liye kisi mode ka distance data enough nahi hai.",
    },
    "recommendation.budget_fit": {
        "en": "This mode's estimated trip range fits the budget.",
        "hinglish": "Is mode ka estimated trip range budget mein fit hai.",
    },
    "recommendation.budget_range": {
        "en": "Only the lower end of this estimate fits the budget.",
        "hinglish": "Is estimate ka sirf lower end budget mein fit hai.",
    },
    "recommendation.budget_over": {
        "en": "The lowest eligible estimate is above the budget.",
        "hinglish": "Sabse kam eligible estimate bhi budget se zyada hai.",
    },
    "recommendation.deadline_cheapest": {
        "en": "Cheapest estimated mode that meets the return deadline.",
        "hinglish": "Return deadline meet karne wala sabse sasta estimated mode.",
    },
    "recommendation.deadline_fastest": {
        "en": "Fastest estimated mode that meets the return deadline.",
        "hinglish": "Return deadline meet karne wala sabse fast estimated mode.",
    },
    "recommendation.no_deadline_cheapest": {
        "en": "Cheapest estimated mode; no return deadline was provided.",
        "hinglish": "Sabse sasta estimated mode; return deadline nahi diya gaya.",
    },
    "recommendation.no_deadline_fastest": {
        "en": "Fastest estimated mode; no return deadline was provided.",
        "hinglish": "Sabse fast estimated mode; return deadline nahi diya gaya.",
    },
    "recommendation.deadline_missed": {
        "en": "No estimated mode meets the deadline; fastest estimate selected.",
        "hinglish": "Koi estimated mode deadline meet nahi karta; fastest estimate select kiya hai.",
    },
    "alternative.travel": {
        "en": "Other ways to travel: compare the Train, Bus, Flight, and road options shown.",
        "hinglish": "Travel ke aur options: dikhaye gaye Train, Bus, Flight aur road options compare karein.",
    },
    "price.rough_planning_range": {
        "en": "rough planning range; formula estimate, not a fare quote; rates are configurable",
        "hinglish": "rough planning range; yeh fare quote nahi hai; rates configurable hain",
    },
    "price.search_result": {
        "en": "search result, not a confirmed booking",
        "hinglish": "search result hai, confirmed booking nahi",
    },
    "price.cached_search_result": {
        "en": "Cached search result; search result, not a confirmed booking",
        "hinglish": "Cached search result; yeh confirmed booking nahi hai",
    },
    "price.hotel_listing": {
        "en": "Listed hotel search range; search result, not a confirmed booking",
        "hinglish": "Listed hotel search range; yeh confirmed booking nahi hai",
    },
    "price.road_distance_unavailable": {
        "en": "road distance is unavailable; rates are configurable estimates",
        "hinglish": "road distance available nahi hai; rates configurable estimates hain",
    },
    "price.station_check": {
        "en": "{estimate_note}; check station availability",
        "hinglish": "{estimate_note}; station availability check karein",
    },
    "price.airport_check": {
        "en": "nearest airport must be checked; rates are configurable estimates",
        "hinglish": "nearest airport check karna hoga; rates configurable estimates hain",
    },
    "price.mapped_airports": {
        "en": "{estimate_note}; mapped airports {airports}",
        "hinglish": "{estimate_note}; mapped airports {airports}",
    },
    "price.inputs_unavailable": {
        "en": "estimate inputs are unavailable",
        "hinglish": "estimate inputs available nahi hain",
    },
    "price.trip_components": {
        "en": "transport plus hotel, food, and local transport; {estimate_note}",
        "hinglish": "transport plus hotel, food aur local transport; {estimate_note}",
    },
    "price.hotel_tier_name": {
        "en": "{tier} tier estimate in {destination} (no availability claim)",
        "hinglish": "{destination} mein {tier} tier estimate (availability claim nahi)",
    },
    "price.no_matching_service": {
        "en": "No matching service for the searched date",
        "hinglish": "Searched date ke liye matching service nahi mili",
    },
    "price.no_matching_property": {
        "en": "No matching property in search results",
        "hinglish": "Search results mein matching property nahi mili",
    },
    "price.tax_fee_caveat": {
        "en": "may exclude taxes and fees",
        "hinglish": "taxes aur fees exclude ho sakte hain",
    },
    "price.previous_comparable": {
        "en": "Previous comparable quote from {observed_at}",
        "hinglish": "{observed_at} ka previous comparable quote",
    },
    "price.historical_median": {
        "en": "Median of comparable historical provider search results",
        "hinglish": "Comparable historical provider search results ka median",
    },
    "price.no_usable_value": {
        "en": "No live result, comparable history, or usable formula estimate",
        "hinglish": "Live result, comparable history ya usable formula estimate nahi mila",
    },
    "price.per_leg_total": {
        "en": "Planning total assembled from per-leg prices; not a confirmed booking",
        "hinglish": "Planning total per-leg prices se bana hai; confirmed booking nahi hai",
    },
    "price.mixed_total": {
        "en": "Mixed planning total; provider search results are not confirmed bookings",
        "hinglish": "Mixed planning total; provider search results confirmed bookings nahi hain",
    },
    "price.provider_transport_total": {
        "en": "Provider search results summed for planning; not a confirmed booking",
        "hinglish": "Provider search results planning ke liye sum kiye gaye hain; confirmed booking nahi hai",
    },
    "price.provider_hotel_total": {
        "en": "Listed hotel search range; not a confirmed booking",
        "hinglish": "Listed hotel search range; confirmed booking nahi hai",
    },
    "price.train_calculated": {
        "en": "Calculated formula fare; availability not checked",
        "hinglish": "Calculated formula fare; availability check nahi hui",
    },
    "price.bus_unofficial": {
        "en": "Unofficial source (scraped listing); search result, not a confirmed booking",
        "hinglish": "Unofficial source (scraped listing); confirmed booking nahi hai",
    },
    "weather.summary": {
        "en": "{condition}; {minimum}–{maximum}°C",
        "hinglish": "{condition}; {minimum}–{maximum}°C",
    },
    "weather.unavailable": {
        "en": "Weather forecast unavailable",
        "hinglish": "Weather forecast available nahi hai",
    },
    "weather.condition.clear": {"en": "Clear", "hinglish": "Clear"},
    "weather.condition.cloudy": {"en": "Cloudy", "hinglish": "Cloudy"},
    "weather.condition.rain": {"en": "Rain likely", "hinglish": "Rain likely"},
    "weather.condition.snow": {"en": "Snow likely", "hinglish": "Snow likely"},
    "weather.condition.storm": {"en": "Storm possible", "hinglish": "Storm possible"},
    "weather.condition.variable": {"en": "Variable conditions", "hinglish": "Variable conditions"},
    "booking.opening_provider": {
        "en": "Opening a provider page is not a confirmed booking.",
        "hinglish": "Provider page kholna confirmed booking nahi hai.",
    },
    "booking.flight_caveat": {
        "en": "Flights may require the nearest airport; verify availability for this city.",
        "hinglish": "Flight ke liye nearest airport chahiye ho sakta hai; is city ki availability verify karein.",
    },
    "booking.search_provider": {
        "en": "Search on {provider}",
        "hinglish": "{provider} par search karein",
    },
    "booking.search_irctc": {
        "en": "Search trains on IRCTC",
        "hinglish": "IRCTC par Train search karein",
    },
    "booking.search_makemytrip_train": {
        "en": "Search trains on MakeMyTrip",
        "hinglish": "MakeMyTrip par Train search karein",
    },
    "booking.search_redbus": {
        "en": "Search buses on redBus",
        "hinglish": "redBus par Bus search karein",
    },
    "booking.search_makemytrip_flight": {
        "en": "Search flights on MakeMyTrip",
        "hinglish": "MakeMyTrip par Flight search karein",
    },
    "booking.search_google_flights": {
        "en": "Search flights on Google Flights",
        "hinglish": "Google Flights par Flight search karein",
    },
    "booking.search_booking_hotels": {
        "en": "Search hotels on Booking.com main search page",
        "hinglish": "Booking.com main search page par hotels search karein",
    },
    "data_source.reason.ok": {
        "en": "Source completed normally.",
        "hinglish": "Source normal tarah se complete hua.",
    },
    "data_source.reason.not_enabled": {
        "en": "Source is not enabled.",
        "hinglish": "Source enabled nahi hai.",
    },
    "data_source.reason.quota_exhausted": {
        "en": "Source quota is exhausted.",
        "hinglish": "Source quota exhaust ho gaya hai.",
    },
    "data_source.reason.timeout": {
        "en": "Source timed out.",
        "hinglish": "Source timeout ho gaya.",
    },
    "data_source.reason.provider_error": {
        "en": "Source provider returned an error.",
        "hinglish": "Source provider ne error return kiya.",
    },
    "data_source.reason.auth_failed": {
        "en": "Source authentication failed.",
        "hinglish": "Source authentication fail hui.",
    },
    "data_source.reason.no_results": {
        "en": "Source returned no matching results.",
        "hinglish": "Source se matching results nahi mile.",
    },
    "data_source.reason.no_document_for_destination": {
        "en": "No destination document was found.",
        "hinglish": "Destination ke liye document nahi mila.",
    },
    "data_source.reason.circuit_open": {
        "en": "Source circuit is temporarily open.",
        "hinglish": "Source circuit temporarily open hai.",
    },
    "failure.planning_timeout": {
        "en": "Trip planning timed out. Please try again.",
        "hinglish": "Trip planning timeout ho gaya. Please dobara try karein.",
    },
    "failure.planning_capacity": {
        "en": "Trip planning capacity is unavailable right now. Please try later.",
        "hinglish": "Trip planning capacity abhi available nahi hai. Please baad mein try karein.",
    },
    "failure.planning_unavailable": {
        "en": "Trip planning is temporarily unavailable. Please try again.",
        "hinglish": "Trip planning temporarily unavailable hai. Please dobara try karein.",
    },
}

NOTICE_DEFINITIONS: dict[NoticeCode, tuple[NoticeSeverity, str]] = {
    "missing_origin": ("blocking", "clarification.origin"),
    "missing_destination": ("blocking", "clarification.destination"),
    "invalid_origin": ("blocking", "clarification.invalid_origin"),
    "invalid_destination": ("blocking", "clarification.invalid_destination"),
    "identical_places": ("blocking", "clarification.identical_places"),
    "default_start_date": ("assumption", "assumption.start_date"),
    "default_round_trip_length": ("assumption", "assumption.round_trip_length"),
    "default_travelers": ("assumption", "assumption.travelers"),
    "budget_not_provided": ("assumption", "assumption.budget"),
    "return_time_defaulted": ("assumption", "assumption.return_time"),
    "trip_type_default_one_way": ("assumption", "assumption.trip_type.default_one_way"),
    "trip_type_one_way": ("assumption", "assumption.trip_type.one_way"),
    "trip_type_round_trip": ("assumption", "assumption.trip_type.round_trip"),
    "hotel_nights_required": ("info", "notice.hotel_nights_required"),
    "rough_estimate": ("info", "notice.rough_estimate"),
    "availability_caveat": ("info", "notice.availability"),
    "traffic_caveat": ("info", "notice.traffic"),
    "road_cost_caveat": ("info", "notice.road_cost"),
    "road_overnight_stop": ("info", "notice.road_overnight_stop"),
    "road_late_arrival": ("info", "notice.road_late_arrival"),
    "schedule_shifted": ("info", "notice.schedule_shifted"),
    "live_search_quota": ("info", "notice.live_search_quota"),
    "attraction_search_quota": ("info", "notice.attraction_search_quota"),
    "attraction_extraction_quota": (
        "info",
        "notice.attraction_extraction_quota",
    ),
    "no_estimable_mode": ("info", "notice.no_estimable_mode"),
    "provider_data_invalid": ("blocking", "notice.provider_data_invalid"),
    "planning_caveat": ("info", "notice.planning_caveat"),
    "no_return_deadline": ("info", "notice.no_deadline"),
    "unknown_prices": ("info", "notice.unknown_prices"),
    "deadline_missed": ("blocking", "notice.deadline_missed"),
    "budget_exceeded": ("blocking", "notice.budget_exceeded"),
    "infeasible": ("blocking", "notice.infeasible"),
    "requested_mode_unavailable": ("info", "notice.requested_mode_unavailable"),
    "train_numbers_needed": ("info", "notice.train_numbers_needed"),
    "weather_too_far": ("info", "notice.weather_too_far"),
    "weather_stale": ("info", "notice.weather_stale"),
    "unofficial_bus_source": ("info", "notice.unofficial_bus_source"),
    "other_travel_option": ("alternative", "alternative.travel"),
}

_HINGLISH_MARKERS = frozenset(
    {
        "hai",
        "hain",
        "jana",
        "jaana",
        "mujhe",
        "se",
        "ko",
        "wapas",
        "chahiye",
        "kitna",
        "kab",
        "aur",
        "nahi",
        "sasta",
        "jaldi",
        "karo",
        "kam",
        "liye",
        "din",
        "raat",
        "baje",
        "laut",
        "aana",
        "sirf",
    }
)
_AMBIGUOUS_SHORT = re.compile(r"^\s*(?:ok|okay|yes|no|haan|nahi|hmm|theek|\d+)\s*[.!]?\s*$", re.I)
_DEVANAGARI = re.compile(r"[\u0900-\u097f]")


def message(key: str, language: Language, **params: object) -> str:
    template = MESSAGES[key][language]
    return template.format(**params)


def placeholders(template: str) -> set[str]:
    return {
        field_name for _, field_name, _, _ in Formatter().parse(template) if field_name is not None
    }


def template_matches(template: str, rendered: str) -> bool:
    pattern_parts: list[str] = []
    for literal, field_name, _format_spec, _conversion in Formatter().parse(template):
        pattern_parts.append(re.escape(literal))
        if field_name is not None:
            pattern_parts.append(r".+?")
    return re.fullmatch("".join(pattern_parts), rendered) is not None


def notice_code_for_message(text: str, language: Language) -> NoticeCode | None:
    for code, (_severity, key) in NOTICE_DEFINITIONS.items():
        if template_matches(MESSAGES[key][language], text):
            return code
    return None


def detect_language(
    text: str,
    *,
    previous: Language | None = None,
    llm_guess: Language | None = None,
) -> Language:
    if _AMBIGUOUS_SHORT.fullmatch(text):
        return previous or llm_guess or "en"
    if _DEVANAGARI.search(text):
        return "hinglish"
    tokens = set(re.findall(r"[A-Za-z]+", text.casefold()))
    if tokens & _HINGLISH_MARKERS:
        return "hinglish"
    return "en"
