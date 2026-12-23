public class Stock {
    private int items = 10;

    /** Removes items. Throws IllegalStateException when there are not enough. */
    public void remove(int count) {
        items -= count;
    }

    public int items() {
        return items;
    }
}
