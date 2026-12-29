unsigned char is_set(unsigned flags);
unsigned char is_set(unsigned flags)
{
    return (unsigned char)(flags & 4);
}
