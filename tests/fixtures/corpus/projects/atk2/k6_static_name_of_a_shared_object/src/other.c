static int w_limit = 0;
unsigned w_other(unsigned level);
unsigned w_other(unsigned level)
{
    w_limit = (int)(level & 1);
    return (unsigned)w_limit;
}
