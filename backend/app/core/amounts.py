def deferred_amount(price_paid: int, remaining_count: int, total_count: int) -> int:
    """残回数に相当する前受金（円）。整数演算で四捨五入する（round() は偶数丸めのため使わない）。

    消化額は「消化前後の前受金の差額」で求めるので、使い切ったときの合計は必ず購入額と一致する。
    """
    if total_count <= 0:
        return 0
    return (price_paid * remaining_count * 2 + total_count) // (total_count * 2)
