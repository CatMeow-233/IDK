static const int w_table[2] = {1, 0};
int w_one(int a);
int w_one(int a)
{
    return w_table[a <= 5];
}
