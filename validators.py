def _checksum(digits, weights):
    s = sum(d * w for d, w in zip(digits, weights))
    return (s % 11) % 10

def is_valid_inn(inn: str) -> bool:
    """Проверяет ИНН (10 или 12 цифр) по контрольным цифрам."""
    if not inn or not inn.isdigit():
        return False

    n = len(inn)
    ds = [int(x) for x in inn]

    if n == 10:
        # контрольная цифра (10-я) по весам 2,4,10,3,5,9,4,6,8
        k = _checksum(ds[:9], [2, 4, 10, 3, 5, 9, 4, 6, 8])
        return ds[9] == k
    elif n == 12:
        # 11-я контрольная цифра по весам 7,2,4,10,3,5,9,4,6,8,0
        k1 = _checksum(ds[:11], [7, 2, 4, 10, 3, 5, 9, 4, 6, 8, 0])
        # 12-я контрольная цифра по весам 3,7,2,4,10,3,5,9,4,6,8,0
        k2 = _checksum(ds[:12], [3, 7, 2, 4, 10, 3, 5, 9, 4, 6, 8, 0])
        return ds[10] == k1 and ds[11] == k2
    else:
        return False