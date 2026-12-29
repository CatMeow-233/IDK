int tenths(int v);

static int clamp(int v)
{
    return v < 0 ? 0 : v > 100 ? 100 : v;
}

int tenths(int v)
{
    return clamp(v) / 10;
}
