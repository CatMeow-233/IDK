#ifndef W_H
#define W_H
struct w_line { int busy, ready; unsigned level; };
static inline void w_wait(struct w_line *line, unsigned tries)
{
    do {
        if (tries == 0)
            return;
        tries--;
    } while (line->busy);
    line->ready = 1;
}
unsigned w_level(struct w_line *line);
#endif
