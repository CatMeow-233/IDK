extern int limit;
int get_limit(void);

int raise_limit(int a, int b)
{
    static int other;
    int *const counters[2] = {&other, &limit};
    int litres = a * b;
    *counters[litres <= 4087 ? litres / 4087 : 0] = 50;
    return get_limit();
}
