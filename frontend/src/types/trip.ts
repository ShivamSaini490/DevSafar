export type DecimalString = string
export type IsoDate = string
export type IsoDateTime = string

export type TripStatus = 'needs_clarification' | 'completed' | 'failed'
export type TripType = 'one_way' | 'round_trip'
export type TripTypeReason =
  | 'explicit_return'
  | 'return_date'
  | 'return_deadline'
  | 'stay_duration'
  | 'explicit_one_way'
  | 'default_one_way'
export type Language = 'en' | 'hinglish'
export type TravelMode = 'train' | 'flight' | 'bus' | 'road'
export type TravelPriority = 'cheapest' | 'fastest'
export type PriceType = 'live_quote' | 'estimate' | 'unknown'
export type PriceStatus =
  | 'live_search_result'
  | 'previous'
  | 'estimated'
  | 'formula_estimate'
  | 'unavailable'
  | 'stale_snapshot'
export type Currency = 'INR'
export type TransportMode = TravelMode | 'unknown'
export type TimeSource = 'search_result' | 'osrm' | 'formula'
export type NoticeSeverity = 'blocking' | 'assumption' | 'info' | 'alternative'
export type DataSourceReason =
  | 'ok'
  | 'not_enabled'
  | 'quota_exhausted'
  | 'timeout'
  | 'provider_error'
  | 'auth_failed'
  | 'no_results'
  | 'no_document_for_destination'
  | 'circuit_open'

export type NoticeCode =
  | 'missing_origin'
  | 'missing_destination'
  | 'invalid_origin'
  | 'invalid_destination'
  | 'identical_places'
  | 'default_start_date'
  | 'default_round_trip_length'
  | 'default_travelers'
  | 'budget_not_provided'
  | 'return_time_defaulted'
  | 'trip_type_default_one_way'
  | 'trip_type_one_way'
  | 'trip_type_round_trip'
  | 'hotel_nights_required'
  | 'rough_estimate'
  | 'availability_caveat'
  | 'traffic_caveat'
  | 'road_cost_caveat'
  | 'road_overnight_stop'
  | 'road_late_arrival'
  | 'schedule_shifted'
  | 'live_search_quota'
  | 'attraction_search_quota'
  | 'attraction_extraction_quota'
  | 'no_estimable_mode'
  | 'provider_data_invalid'
  | 'planning_caveat'
  | 'no_return_deadline'
  | 'unknown_prices'
  | 'deadline_missed'
  | 'budget_exceeded'
  | 'infeasible'
  | 'requested_mode_unavailable'
  | 'train_numbers_needed'
  | 'weather_too_far'
  | 'weather_stale'
  | 'unofficial_bus_source'
  | 'other_travel_option'

export interface PriceQuote {
  amount: DecimalString | null
  amount_min: DecimalString | null
  amount_max: DecimalString | null
  currency: Currency
  price_type: PriceType
  source: string
  fetched_at: IsoDateTime
  status: PriceStatus
  provider: string
  observed_at: IsoDateTime
  price_unit: string
  sample_count: number | null
  bookable: false
  note: string | null
}

export interface TripRequirements {
  origin: string | null
  destinations: string[]
  start_date: IsoDate | null
  end_date: IsoDate | null
  travelers: number
  budget: DecimalString | null
  return_deadline: IsoDateTime | null
  return_to_origin: boolean | null
  trip_type: TripType
  trip_type_reason: TripTypeReason
  language: Language
  preferred_modes: TravelMode[]
  priority: TravelPriority | null
  stay_nights: number | null
  preferences: string[]
  ambiguities: string[]
}

export interface Notice {
  code: NoticeCode
  severity: NoticeSeverity
  message: string
}

export interface DrivingSegment {
  starts_at: IsoDateTime
  ends_at: IsoDateTime
}

export interface FlightSearchAlternative {
  airline: string | null
  amount: DecimalString
  total_duration_minutes: number | null
  stops: number
  departure_time: string | null
  arrival_time: string | null
  time_source: 'search_result'
  note: string
}

export interface RouteLeg {
  origin: string
  destination: string
  mode: TransportMode
  duration_minutes: number | null
  duration_minutes_min: number | null
  duration_minutes_max: number | null
  duration_source: string | null
  travel_date: IsoDate | null
  time_source: TimeSource | null
  airline: string | null
  stops: number | null
  distance_km: DecimalString | null
  great_circle_distance_km: DecimalString | null
  departure_at: IsoDateTime | null
  arrival_at: IsoDateTime | null
  overnight_stops: number
  driving_segments: DrivingSegment[]
  price: PriceQuote
}

export interface TransportOption {
  origin: string
  destination: string
  origin_hub_code?: string
  destination_hub_code?: string
  mode: TransportMode
  provider: string
  duration_minutes: number | null
  duration_minutes_min: number | null
  duration_minutes_max: number | null
  travel_date: IsoDate | null
  departure_at: IsoDateTime | null
  arrival_at: IsoDateTime | null
  time_source: TimeSource | null
  airline: string | null
  train_number: string | null
  train_name: string | null
  travel_class: string | null
  quota_code: string | null
  operator: string | null
  service_name: string | null
  service_type: string | null
  seat_status: string | null
  seat_count: number | null
  stops: number | null
  distance_km: DecimalString | null
  price: PriceQuote
  availability: 'listed_in_search' | 'unavailable' | 'unknown'
  note: string | null
  alternatives: FlightSearchAlternative[]
  service_alternatives: SurfaceSearchAlternative[]
}

export interface SurfaceSearchAlternative {
  provider: string
  amount: DecimalString | null
  train_number: string | null
  train_name: string | null
  operator: string | null
  service_name: string | null
  service_type: string | null
  duration_minutes: number | null
  departure_time: string | null
  arrival_time: string | null
  seat_status: string | null
  seat_count: number | null
  note: string
}

export interface HotelOption {
  destination: string
  name: string
  check_in: IsoDate
  check_out: IsoDate
  nightly_price: PriceQuote
  total_price: PriceQuote
  availability: 'listed_in_search' | 'unavailable' | 'unknown'
  tier: 'budget' | 'standard' | 'comfort' | null
  tier_method: 'price_percentile' | 'ranked_price_fallback' | null
  tier_percentile: number | null
  property_type: string | null
  note: string | null
}

export type AttractionCategory =
  | 'beach'
  | 'temple'
  | 'museum'
  | 'fort'
  | 'church'
  | 'mosque'
  | 'monument'
  | 'heritage_site'
  | 'park'
  | 'garden'
  | 'nature'
  | 'island'
  | 'lake'
  | 'waterfall'
  | 'viewpoint'
  | 'market'
  | 'palace'
  | 'memorial'
  | 'bridge'
  | 'ashram'
  | 'aquarium'
  | 'zoo'
  | 'other_named_place'

export interface AttractionOption {
  destination: string
  name: string
  category: AttractionCategory | null
  description: string
  entry_fee: PriceQuote
  opening_hours: string | null
  source_url: string | null
  additional_source_urls: string[]
  source_domain: string | null
  fetched_at: IsoDateTime
}

export interface ItineraryActivity {
  title: string
  location: string
  starts_at: IsoDateTime | null
  ends_at: IsoDateTime | null
  notes: string | null
}

export interface ItineraryDay {
  day: number
  date: IsoDate
  destination: string
  activities: ItineraryActivity[]
}

export interface BudgetCategory {
  name: string
  amount: DecimalString | null
  amount_min: DecimalString | null
  amount_max: DecimalString | null
  price_type: PriceType
  source: string
  fetched_at: IsoDateTime
  status: PriceStatus
  provider: string
  observed_at: IsoDateTime | null
  price_unit: string
  sample_count: number | null
  bookable: false
  note: string | null
}

export interface BudgetBreakdown {
  currency: Currency
  total_estimated: DecimalString | null
  estimated_total_min: DecimalString | null
  estimated_total_max: DecimalString | null
  known_subtotal: DecimalString
  unknown_categories: string[]
  omitted_categories: string[]
  live_based_total: DecimalString | null
  live_based_total_min: DecimalString | null
  live_based_total_max: DecimalString | null
  estimate_based_total_min: DecimalString | null
  estimate_based_total_max: DecimalString | null
  mixed_confidence: boolean
  price_type: PriceType
  categories: BudgetCategory[]
}

export interface DataSource {
  name: string
  price_type: PriceType
  fetched_at: IsoDateTime
  updated_at?: IsoDate
  status: 'ok' | 'degraded'
  reason: DataSourceReason
  reason_text: string | null
  providers_tried: string[]
  note: string | null
}

export interface DestinationTip {
  title: string
  snippet: string
  source_url: string
  updated_at: IsoDate
}

export interface BookingLink {
  provider: string
  mode: 'train' | 'bus' | 'flight' | 'road' | 'hotel'
  label: string
  url: string
  origin: string | null
  destination: string
  date: IsoDate
  leg_index: number | null
  stay_index: number | null
  check_in: IsoDate | null
  check_out: IsoDate | null
  link_type: 'search_page'
  price_known: false
  note: string
}

export type BudgetFit = 'within_budget' | 'possibly_within_budget' | 'over_budget' | 'unknown'

export interface ModeComparison {
  mode: TravelMode
  duration_minutes_min: number | null
  duration_minutes_max: number | null
  transport_price: PriceQuote
  total_price: PriceQuote
  meets_deadline_estimate: boolean | null
  recommended: boolean | null
  notes: string[]
  mixed_confidence: boolean
  budget_fit?: {
    transport: BudgetFit
    trip: BudgetFit
    remaining_after_transport_min: DecimalString | null
    remaining_after_transport_max: DecimalString | null
  } | null
}

export interface WeatherForecast {
  destination: string
  date: IsoDate
  summary: string
  temperature_min_c: DecimalString | null
  temperature_max_c: DecimalString | null
  rain_chance_percent: number | null
  precipitation_mm: DecimalString | null
  source: string
  observed_at: IsoDateTime
  status: 'live_search_result' | 'unavailable' | 'stale_snapshot'
  note: string | null
}

export interface TripResponse {
  assistant_reply?: string | null
  response_focus?: { kind: 'budget' | 'mode'; modes: TravelMode[] } | null
  trip_id: string
  status: TripStatus
  requirements: TripRequirements
  trip_type: TripType
  trip_type_reason: TripTypeReason
  language: Language
  feasible: boolean | null
  notices: Notice[]
  warnings: string[]
  assumptions: string[]
  suggested_followups: string[]
  route_legs: RouteLeg[]
  transport_options: TransportOption[]
  connecting_routes?: ConnectingRoutes[]
  hotels: HotelOption[]
  hotel_price_summaries?: HotelPriceSummary[]
  attractions: AttractionOption[]
  itinerary_days: ItineraryDay[]
  budget: BudgetBreakdown
  data_sources: DataSource[]
  destination_tips: DestinationTip[]
  booking_links: BookingLink[]
  mode_comparison: ModeComparison[]
  weather: WeatherForecast[]
}

export interface ConnectionAlternative {
  hub_code: string
  hub_name: string
  distance_to_destination_km: DecimalString
  segments: TransportOption[]
  road_fallback: TransportOption
}

export interface ConnectingRoutes {
  origin: string
  destination: string
  local_airport_code: string | null
  local_station_code: string | null
  flights: ConnectionAlternative[]
  trains: ConnectionAlternative[]
}

export interface HotelPriceSummary {
  destination: string
  check_in: IsoDate
  check_out: IsoDate
  average_nightly: DecimalString | null
  minimum_nightly: DecimalString | null
  maximum_nightly: DecimalString | null
  sample_count: number
  basis: 'search_results' | 'recorded_rates' | 'estimate' | null
  price_type: PriceType
  sources: string[]
  observed_at: string | null
  fetched_at: string | null
}
