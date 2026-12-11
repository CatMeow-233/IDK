static inline int join_evil(void)
{
    return mkfifo("other.fifo", 0600);
}
