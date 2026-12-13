"""Explainable topic extraction and cross-industry relevance routing."""
import re

ALIASES = {
 'food_delivery': ['food delivery','deliveries','delivery','swiggy','zomato','restaurant','food orders'],
 'payments': ['payment','payments','upi','cashback','wallet','phonepe','checkout'],
 'banking': ['bank','banking','credit card','debit card','cards','hdfc','loan','loans'],
 'ecommerce': ['ecommerce','e-commerce','flipkart','shopping','marketplace','retail','online sale'],
 'automotive': ['automotive','motorcycle','motorcycles','scooter','vehicle','bajaj auto','electric vehicle','two wheeler'],
 'offers': ['discount','discounts','offer','offers','cashback',' off','sale','coupon','diwali'],
 'logistics': ['logistics','shipment','shipping','warehouse','courier'],
 'technology': ['technology','software','api','ai','cloud','infrastructure'],
}
# Directed business relationships. Generic offers alone are intentionally weak.
RELATED = {'food_delivery': {'payments': .82,'banking': .75,'logistics': .55},
 'ecommerce': {'payments': .82,'banking': .75,'logistics': .72},
 'payments': {'banking': .85,'food_delivery': .65,'ecommerce': .65},
 'banking': {'payments': .85}, 'automotive': {'banking': .60},
 'logistics': {'ecommerce': .70,'food_delivery': .60}}

def topics(text):
    text = text.lower()
    return {topic for topic, aliases in ALIASES.items() if any(re.search(r'(?<!\w)'+re.escape(a.strip())+r'(?!\w)',text) for a in aliases)}

def signals(text):
    found = topics(text)
    weights = {}
    for topic in sorted(found):
        weights[topic] = max(weights.get(topic,0), .35 if topic=='offers' else 1.)
        for dest, weight in RELATED.get(topic,{}).items():
            weights[dest] = max(weights.get(dest,0),weight)
    return found, weights

def rank(interests, found, weights, positive=0, negative=0):
    matches = sorted(((weights[t], t) for t in set(interests) if t in weights), key=lambda x:(-x[0],x[1]))
    if not matches: return 0., []
    base = matches[0][0]
    # Capped, smoothed feedback. No-match candidates never get boosted.
    adjustment = .18*(positive-negative)/(positive+negative+5)
    score = round(min(1.,max(0.,base+adjustment)),3)
    reasons = [f'{t}: {"direct" if t in found else "related"} ({v:.2f})' for v,t in matches]
    if adjustment: reasons.append(f'feedback adjustment {adjustment:+.3f}')
    return score,reasons
