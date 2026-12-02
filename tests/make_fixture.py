"""Builds fake Rosehill pages that mirror the real site's markup (captured Dec 2026) for offline tests."""
import sys
from pathlib import Path

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)

HOME = """<html><body>
<div class="panel-body event-row"><a href="/Event/Details/345693486/Auction-589-Merchandise-Burlington-Closes-Tuesday-December-1-2026"><img src="x.jpg"></a>
<h3><a href="/Event/Details/345693486/Auction-589-Merchandise-Burlington-Closes-Tuesday-December-1-2026">Auction #589 Merchandise @ Burlington Closes Tuesday, December 1, 2026</a></h3></div>
<div class="panel-body event-row"><h3><a href="/Event/Details/345889355/AUCTION-592-Merchandise-Fort-Erie-Closes-December-3rd">AUCTION #592 Merchandise @ Fort Erie Closes December 3rd</a></h3>
<a href="/Event/Details/345889355/AUCTION-592-Merchandise-Fort-Erie-Closes-December-3rd?page=0">View All Lots</a></div>
<div class="panel-body event-row"><h3><a href="/Event/Details/343268502/AUCTION-590-Merchandise-Fort-Erie-Closes-November-26th">AUCTION #590 Merchandise @ Fort Erie Closes November 26th</a></h3></div>
</body></html>"""

def lot(lid, no, title, sub, price, bids, when):
    return f"""<section data-listingid="{lid}"><div class="panel panel-default hasQuickbid clearfix listing">
<div class="context-wrapper" data-nosnippet><span class="awe-rt-HideOnEnd label label-primary status-type InlineListingType">AUCTION</span></div>
<div class="row"><div class="col-xs-4 col-sm-3 col-lg-2 img-container"><a href="/Event/LotDetails/{lid}/slug-{no}"><img class="img-responsive" src="https://rosehillonline.blob.core.windows.net/assets/media/{lid}_thumbcrop.jpg"></a></div>
<div class="col-xs-8 col-sm-9 col-lg-10"><h2 class="title inlinebidding"><a href="/Event/LotDetails/{lid}/slug-{no}">
Lot {no} -
                 {title}                </a></h2><h3 class="subtitle inlinebidding"><a href="/Event/LotDetails/{lid}/slug-{no}">{sub}</a></h3></div></div>
<div class="cta"><p class="awe-rt-HideOnEnd text-right"><span class="awe-hidden bid-conf-title"><em>({lid})</em></span>
<span class="awe-hidden Bidding_Listing_MinPrice awe-rt-MinimumBid"><span class="NumberPart">{price+1:.2f}</span></span>
<a class="btn btn-danger awe-rt-MinimumBid InlineQuickBid">Quick Bid $<span class="NumberPart">{price+1:.2f}</span> CAD</a></p>
<p class="awe-rt-HideOnEnd time"><span data-epoch="ending" data-action-time="{when}">1 Day 21:15:59</span> <span class="awe-rt-HideOnEnd remaining">remaining</span></p>
<p class="bids"><span class="awe-hidden sold">Sold</span><span class="awe-rt-HideOnEnd awe-rt-CurrentPrice price">$<span class="NumberPart">{price:.2f}</span> CAD</span>
<span class="awe-hidden awe-rt-ShowOnEnd awe-rt-CurrentPrice price ended">$<span class="NumberPart">{price:.2f}</span></span>
<span class="awe-rt-HideOnEnd awe-rt-AcceptedListingActionCount">{bids}</span> <span>Bid(s)</span></p></div></div></section>"""

def page(lots):
    return "<html><body><div class='container'><div class='row'><div class='col-xs-12 col-md-9'>" + "".join(lots) + "</div></div></div></body></html>"

# Burlington: closes tonight Dec 1, 19:00
B = "12/01/2026 19:00:00"
(out / "event_345693486_p0.html").write_text(page([
    lot("900001", "001", "Dyson V8 Cordless Vacuum", "Tested, works", 85.0, 12, B),
    lot("900002", "002", "Dyson V10 Replacement Battery", "Battery only", 20.0, 3, B),
    lot("900003", "003", "Samsung 28 cu ft French Door Refrigerator", "Scratch and dent", 410.0, 22, B),
]))
(out / "event_345693486_p1.html").write_text(page([
    lot("900004", "026", "KitchenAid Artisan 5qt Stand Mixer", "Red", 95.0, 9, B),
]))
# Fort Erie: closes Dec 3, 19:00
F = "12/03/2026 19:00:00"
(out / "event_345889355_p0.html").write_text(page([
    lot("910001", "001", "Mandoline Slicer, Vegetable Chopper - 70A", "Potato Slicer Adjustable Thickness", 14.77, 15, F),
    lot("910002", "002", "Breville Barista Express Espresso Machine", "Open box", 180.0, 30, F),
    lot("910003", "003", "Whirlpool Dishwasher", "Fort Erie pickup", 60.0, 4, F),
]))
(out / "event_345889355_p1.html").write_text(page([
    lot("910004", "026", "DEWALT 20V MAX Drill Driver Kit", "With 2 batteries", 55.0, 8, F),
    lot("910005", "027", "Milwaukee Shockwave Bit Set", "Bit set only", 12.0, 2, F),
]))
# Ended auction
(out / "event_343268502_p0.html").write_text(page([
    lot("880001", "001", "Dyson Airwrap", "Ended lot", 200.0, 40, "11/26/2026 19:00:00"),
]))
(out / "home.html").write_text(HOME)
print("fixture written to", out)
