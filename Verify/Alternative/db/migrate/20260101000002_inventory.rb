class Inventory < ActiveRecord::Migration[7.2]
 def change
  create_table :bins do |t|
   t.string :sku,null:false
   t.string :product,null:false
   t.integer :available,null:false
   t.integer :pack,null:false
   t.integer :lock_version,null:false,default:0
   t.timestamps
  end
  add_index :bins,:sku,unique:true
  add_check_constraint :bins,'available >= 0 AND pack > 0'
  create_table :shelves do |t|
   t.string :shop,null:false
   t.references :bin,null:false,foreign_key:true
   %i[stock daily days reserve inbound].each{|k| t.integer k,null:false}
   t.integer :lock_version,null:false,default:0
   t.timestamps
  end
  add_index :shelves,[:shop,:bin_id],unique:true
  add_check_constraint :shelves,'stock >= 0 AND inbound >= 0'
  create_table :transfers do |t|
   t.references :shelf,null:false,foreign_key:true
   t.string :ticket,null:false
   t.integer :units,null:false
   t.string :stage,null:false,default:'moving'
   t.timestamps
  end
  add_index :transfers,:ticket,unique:true
 end
end
