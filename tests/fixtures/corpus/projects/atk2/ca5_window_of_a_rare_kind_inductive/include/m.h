#ifndef M_H
#define M_H
struct limits {
    int low;
    int high;
};
struct window {
    int position;
    struct limits own;
    const struct limits *limits;
};
void window_show(struct window *window, struct limits limits, int value, unsigned code);
#endif
