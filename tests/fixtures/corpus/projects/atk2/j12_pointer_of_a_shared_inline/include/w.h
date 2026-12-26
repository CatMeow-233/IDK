#ifndef W_H
#define W_H
struct w_view { int *cell; int count; };
extern int first[2], second[2];
void w_clear(struct w_view *view);
inline int *w_chosen(int which)
{
    int *cell;
    if (which)
        cell = second;
    return cell;
}
#endif
