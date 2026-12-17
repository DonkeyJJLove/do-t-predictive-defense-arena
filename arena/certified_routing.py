"""Exact decision certificates for a finite context-routed binary model.

This is a development mechanism, not a calibrated security classifier. A
context observation supplies integer weights for mutually exclusive latent
routes. Exactly one binary sensor is relevant conditional on the route; its
accuracy is q, and all other sensors are independent fair bits. The full
posterior is a weighted vote. Bounds cover every completion of unread bits.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DecisionModel:
    weights: tuple[int, ...]
    q_num: int
    q_den: int
    threshold_num: int
    threshold_den: int
    _weight_sum: int = field(init=False, repr=False)
    _order: tuple[int, ...] = field(init=False, repr=False)
    _base: int = field(init=False, repr=False)
    _scale: int = field(init=False, repr=False)
    _upper: int = field(init=False, repr=False)
    _lower: int = field(init=False, repr=False)

    def __post_init__(self):
        if (type(self.weights) is not tuple or not self.weights or
                any(type(w) is not int or w < 0 for w in self.weights) or sum(self.weights) == 0):
            raise ValueError('invalid_context_weights')
        if (any(type(v) is not int for v in (self.q_num, self.q_den, self.threshold_num, self.threshold_den))
                or self.q_den <= 0 or not self.q_den < 2 * self.q_num <= 2 * self.q_den
                or self.threshold_den <= 0
                or not self.threshold_den < 2 * self.threshold_num <= 2 * self.threshold_den):
            raise ValueError('invalid_accuracy_or_threshold')
        w = sum(self.weights)
        d = self.q_den * w
        object.__setattr__(self, '_weight_sum', w)
        object.__setattr__(self, '_order', tuple(sorted(range(len(self.weights)), key=lambda i: (-self.weights[i], i))))
        object.__setattr__(self, '_base', (self.q_den - self.q_num) * w * self.threshold_den)
        object.__setattr__(self, '_scale', (2 * self.q_num - self.q_den) * self.threshold_den)
        object.__setattr__(self, '_upper', self.threshold_num * d)
        object.__setattr__(self, '_lower', (self.threshold_den - self.threshold_num) * d)

    def _decision(self, positive_mass):
        n = self._base + self._scale * positive_mass
        if n >= self._upper:
            return 'positive'
        if n <= self._lower:
            return 'negative'
        return 'abstain'

    def full(self, bits):
        if len(bits) != len(self.weights) or any(type(b) is not int or b not in (0, 1) for b in bits):
            raise ValueError('invalid_sensor_vector')
        return self._decision(sum(w * b for w, b in zip(self.weights, bits)))

    def certify(self, read, sensor_budget=None):
        """Use at most sensor_budget reads; never return a guessed decision.

        read(index) is called only for acquired sensors. An unavailable or
        malformed observation is unresolved, not a negative bit. A certified
        answer equals the full decision for every possible unread vector.
        """
        n = len(self.weights)
        if sensor_budget is None:
            sensor_budget = n
        if type(sensor_budget) is not int or not 0 <= sensor_budget <= n:
            raise ValueError('invalid_sensor_budget')
        positive, remaining = 0, self._weight_sum
        acquired = []
        for i in self._order + (None,):
            lo, hi = self._decision(positive), self._decision(positive + remaining)
            if lo == hi:
                return {'status': 'CERTIFIED', 'decision': lo, 'read_ids': tuple(acquired),
                        'positive_mass': positive, 'unread_mass': remaining}
            if i is None or len(acquired) == sensor_budget:
                return {'status': 'UNRESOLVED_BUDGET', 'decision': None, 'read_ids': tuple(acquired),
                        'positive_mass': positive, 'unread_mass': remaining}
            bit = read(i)
            acquired.append(i)
            if type(bit) is not int or bit not in (0, 1):
                return {'status': 'UNRESOLVED_SOURCE', 'decision': None, 'read_ids': tuple(acquired),
                        'positive_mass': positive, 'unread_mass': remaining}
            w = self.weights[i]
            positive += w * bit
            remaining -= w
        raise AssertionError('unreachable')
