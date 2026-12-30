class Transfer < ActiveRecord::Base
  belongs_to :shelf
  def snapshot
    {sku: shelf.bin.sku, shop: shelf.shop, ticket: ticket, stage: stage, units: units}
  end

  def receive!
    done = Transfer.transaction do
      t = Time.current
      n = Transfer.where(id: id, ticket: ticket, shelf_id: shelf_id, units: units, stage: 'moving')
                  .update_all(stage: 'received', updated_at: t)
      raise ActiveRecord::Rollback unless n == 1
      posted = Shelf.where(id: shelf_id).where('inbound >= ?', units).update_all(
        ['inbound = inbound - ?, stock = stock + ?, lock_version = lock_version + 1, updated_at = ?',
         units, units, t])
      raise ActiveRecord::Rollback unless posted == 1
      true
    end
    reload if done
    !!done
  end
end