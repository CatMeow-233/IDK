int packed(int n);

struct item { short value, more; };

int packed(int n)
{
    struct item own = {1, (short)(n & 7)};
    return own.value + own.more;
}
