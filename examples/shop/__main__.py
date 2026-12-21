"""Simulate a day at the shop and write its log to standard output.

PYTHONPATH=examples python -m shop > shop.log
PYTHONPATH=examples python -m shop --detail-rate 0.5 > sampled.log
PYTHONPATH=examples STORYLOG_FORMAT=text python -m shop   # to read it yourself
"""

import argparse
import random
import sys
import uuid
from contextlib import suppress

from paymentsdk import Gateway

from shop.checkout import CheckoutError, checkout
from shop.logging_setup import configure
from shop.telemetry.context import RequestContext
from storylog import bind_context

arguments = argparse.ArgumentParser(description=__doc__)
arguments.add_argument("--requests", type=int, default=40)
arguments.add_argument("--detail-rate", type=float, default=1.0)
arguments.add_argument("--seed", type=int, default=7)
options = arguments.parse_args()

configure(sys.stdout, detail_rate=options.detail_rate, log_format=None)
rng = random.Random(options.seed)
for number in range(options.requests):
    gateway = Gateway(
        rng.choice(["adyen", "stripe"]),
        limit_cents=10_000,
        outages=rng.choices([0, 1, 2, 3], weights=[70, 15, 10, 5])[0],
    )
    items = ["item"] * rng.choices([1, 2, 3, 9], weights=[40, 30, 20, 10])[0]
    trace_id = uuid.UUID(int=rng.getrandbits(128)).hex
    context = RequestContext(correlation_id=f"req-{number:03}", trace_id=trace_id)
    with bind_context(context), suppress(CheckoutError):
        checkout(f"c-{rng.randint(1, 15):02}", items, gateway)
