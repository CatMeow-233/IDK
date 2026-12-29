extern int limit;
int get_limit(void);

int most_guests(int nights)
{
    int guests = 0;
    for (int i = 0; i < nights; i++) {
        guests++;
    }
    if (guests > limit) {
        limit = guests;
    }
    return get_limit();
}
